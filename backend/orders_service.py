"""Hold, pay and cancel. Every function runs in ONE database transaction.

Isolation level: READ COMMITTED (Postgres default). It is enough because the
stock is changed with an atomic conditional UPDATE: a second transaction waits
for the row lock and then re-checks the WHERE condition on the new row version.

Lock order is always: order -> hold -> ticket tier (avoids deadlocks).
Queue admission (core module, Redis) is checked AFTER the idempotency key,
so a retry of a successful hold still gets the stored response even though
the user has already left the queue.
"""
import uuid

import redis

import idempotency
import queue_service
from db import get_conn
from idempotency import ServiceError

HOLD_MINUTES = 5


def refund_policy(order_status, drop_ends_at, now):
    """Pure business rule for DELETE /orders/{id}. Returns what to do.

    starts_at..ends_at is the sales window of a drop (core module).
    A paid order can be refunded only while sales are still going,
    so the returned seats can be sold again.
    """
    if order_status in ("cancelled", "refunded"):
        return "already_done"
    if order_status == "pending":
        return "release"
    if order_status == "paid":
        if now < drop_ends_at:
            return "refund"
        return "too_late"
    raise ValueError(f"unknown order status: {order_status}")


def release_hold(conn, hold_id, new_status):
    """Give the seats of an active hold back. Shared with the worker (module 4)."""
    row = conn.execute(
        "UPDATE holds SET status = %s WHERE id = %s AND status = 'active' "
        "RETURNING tier_id, qty",
        (new_status, hold_id),
    ).fetchone()
    if row is None:
        return False
    tier_id, qty = row
    conn.execute(
        "UPDATE ticket_tiers SET available_qty = available_qty + %s WHERE id = %s",
        (qty, tier_id),
    )
    conn.execute(
        "UPDATE orders SET status = 'cancelled', updated_at = now() "
        "WHERE hold_id = %s AND status = 'pending'",
        (hold_id,),
    )
    return True


def create_hold(user_id, drop_id, tier_id, qty, idem_key):
    replayed, status_code, body = _create_hold_tx(user_id, drop_id, tier_id, qty, idem_key)
    if not replayed:
        # The transaction is committed: free the queue slot for the next user.
        # A Redis error here must not turn a successful purchase into a failure;
        # the user just stays in the queue (accepted anomaly).
        try:
            queue_service.leave_queue(drop_id, user_id)
        except redis.exceptions.RedisError:
            pass
    return status_code, body


def _create_hold_tx(user_id, drop_id, tier_id, qty, idem_key):
    """One transaction. Returns (replayed, status_code, body)."""
    endpoint = f"POST /drops/{drop_id}/hold"
    payload = {"tier_id": tier_id, "qty": qty}
    with get_conn() as conn:
        saved = idempotency.begin(conn, user_id, idem_key, endpoint, payload)
        if saved is not None:
            return True, saved[0], saved[1]

               # Redis errors propagate and become 503 (see main.py).
        if not queue_service.is_admitted(drop_id, user_id):
            raise ServiceError(403, "You are not admitted from the queue yet")

                # A drop is open inside its sales window (starts_at..ends_at) unless
        # an admin closed it. Computed from time, so no background job is needed.
        drop = conn.execute(
            "SELECT status, max_per_user, "
            "now() >= starts_at AND now() < ends_at "
            "FROM drops WHERE id = %s",
            (drop_id,),
        ).fetchone()
        if drop is None:
            raise ServiceError(404, "Drop not found")
        status, max_per_user, in_sales_window = drop
        if status == "closed" or not in_sales_window:
            raise ServiceError(409, "Drop is not open for sales")

        tier = conn.execute(
            "SELECT 1 FROM ticket_tiers WHERE id = %s AND drop_id = %s",
            (tier_id, drop_id),
        ).fetchone()
        if tier is None:
            raise ServiceError(404, "Ticket tier not found in this drop")

        # Serialize requests of the same user for the same drop,
        # otherwise two parallel requests could both pass the limit check.
        conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (user_id, drop_id))
        already = conn.execute(
            "SELECT COALESCE(SUM(h.qty), 0) FROM holds h "
            "JOIN ticket_tiers t ON t.id = h.tier_id "
            "LEFT JOIN orders o ON o.hold_id = h.id "
            "WHERE h.user_id = %s AND t.drop_id = %s "
            "AND (h.status = 'active' OR o.status = 'paid')",
            (user_id, drop_id),
        ).fetchone()[0]
        if already + qty > max_per_user:
            raise ServiceError(409, f"Limit is {max_per_user} tickets per user")

        # The core protection against double selling.
        row = conn.execute(
            "UPDATE ticket_tiers SET available_qty = available_qty - %s "
            "WHERE id = %s AND available_qty >= %s RETURNING price_cents",
            (qty, tier_id, qty),
        ).fetchone()
        if row is None:
            raise ServiceError(409, "Sold out")
        price_cents = row[0]

        hold_id, expires_at = conn.execute(
            "INSERT INTO holds (user_id, tier_id, qty, expires_at) "
            "VALUES (%s, %s, %s, now() + make_interval(mins => %s)) "
            "RETURNING id, expires_at",
            (user_id, tier_id, qty, HOLD_MINUTES),
        ).fetchone()
        order_id = conn.execute(
            "INSERT INTO orders (hold_id, total_cents) VALUES (%s, %s) RETURNING id",
            (hold_id, price_cents * qty),
        ).fetchone()[0]

        body = {
            "hold_id": hold_id,
            "order_id": order_id,
            "tier_id": tier_id,
            "qty": qty,
            "total_cents": price_cents * qty,
            "expires_at": expires_at.isoformat(),
        }
        idempotency.finish(conn, user_id, idem_key, 201, body)
        return False, 201, body


def _lock_order(conn, order_id, user_id):
    # FOR UPDATE locks the order row and its hold row.
    row = conn.execute(
        "SELECT o.status, o.total_cents, h.id, h.user_id, h.status, "
        "h.expires_at <= now(), d.ends_at, now() "
        "FROM orders o "
        "JOIN holds h ON h.id = o.hold_id "
        "JOIN ticket_tiers t ON t.id = h.tier_id "
        "JOIN drops d ON d.id = t.drop_id "
        "WHERE o.id = %s FOR UPDATE OF o, h",
        (order_id,),
    ).fetchone()
    # Someone else's order looks the same as a missing one.
    if row is None or row[3] != user_id:
        raise ServiceError(404, "Order not found")
    return {
        "status": row[0],
        "total_cents": row[1],
        "hold_id": row[2],
        "hold_status": row[4],
        "hold_expired": row[5],
        "drop_ends_at": row[6],
        "now": row[7],
    }


def _payment_body(order_id, payment_id, amount, provider_ref):
    return {
        "order_id": order_id,
        "status": "paid",
        "payment_id": payment_id,
        "amount_cents": amount,
        "provider_ref": provider_ref,
    }


def pay_order(user_id, order_id, idem_key=None):
    endpoint = f"POST /orders/{order_id}/pay"
    with get_conn() as conn:
        if idem_key:
            saved = idempotency.begin(conn, user_id, idem_key, endpoint, {})
            if saved is not None:
                return saved

        order = _lock_order(conn, order_id, user_id)

        if order["status"] == "paid":
            # Paying twice is safe: return the payment that already exists.
            p = conn.execute(
                "SELECT id, amount_cents, provider_ref FROM payments "
                "WHERE order_id = %s AND status = 'succeeded'",
                (order_id,),
            ).fetchone()
            return 200, _payment_body(order_id, *p)

        if order["status"] != "pending":
            raise ServiceError(409, f"Order is {order['status']}")

        if order["hold_status"] != "active" or order["hold_expired"]:
            # Expired: give seats back now and COMMIT that, then answer 409.
            release_hold(conn, order["hold_id"], "expired")
            return 409, {"detail": "Hold expired, seats were released"}

        # Payment provider is simulated: we just record a successful payment.
        provider_ref = f"sim_{uuid.uuid4().hex}"
        payment_id = conn.execute(
            "INSERT INTO payments (order_id, amount_cents, status, provider_ref) "
            "VALUES (%s, %s, 'succeeded', %s) RETURNING id",
            (order_id, order["total_cents"], provider_ref),
        ).fetchone()[0]
        conn.execute(
            "UPDATE orders SET status = 'paid', updated_at = now() WHERE id = %s",
            (order_id,),
        )
        conn.execute(
            "UPDATE holds SET status = 'converted' WHERE id = %s", (order["hold_id"],)
        )

        body = _payment_body(order_id, payment_id, order["total_cents"], provider_ref)
        if idem_key:
            idempotency.finish(conn, user_id, idem_key, 200, body)
        return 200, body


def cancel_order(user_id, order_id):
    with get_conn() as conn:
        order = _lock_order(conn, order_id, user_id)
        action = refund_policy(order["status"], order["drop_ends_at"], order["now"])

        if action == "already_done":
            return 200, {"order_id": order_id, "status": order["status"]}

        if action == "too_late":
            raise ServiceError(409, "Refunds are closed: the drop sales window has ended")

        if action == "release":
            release_hold(conn, order["hold_id"], "released")
            return 200, {"order_id": order_id, "status": "cancelled"}

        # action == "refund": paid order, seats go back to the tier.
        conn.execute(
            "UPDATE ticket_tiers t SET available_qty = t.available_qty + h.qty "
            "FROM holds h WHERE h.id = %s AND t.id = h.tier_id",
            (order["hold_id"],),
        )
        conn.execute(
            "UPDATE payments SET status = 'refunded' "
            "WHERE order_id = %s AND status = 'succeeded'",
            (order_id,),
        )
        conn.execute(
            "UPDATE orders SET status = 'refunded', updated_at = now() WHERE id = %s",
            (order_id,),
        )
        return 200, {"order_id": order_id, "status": "refunded"}