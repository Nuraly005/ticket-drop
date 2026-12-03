"""Integration tests for module 3 on a REAL PostgreSQL database.

Locks, isolation and constraints cannot be tested with SQLite or mocks,
so these tests need a separate test database (TEST_DATABASE_URL).
They are skipped if that database is not reachable.
"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

import db
import main
import orders_service
import queue_service
import redis
import security
from idempotency import ServiceError

TEST_DB = os.getenv(
    "TEST_DATABASE_URL", "postgresql://ticket:ticket@localhost:5433/ticketdrop_test"
)
BACKEND_DIR = Path(__file__).resolve().parent.parent
TABLES = "users, drops, ticket_tiers, holds, orders, payments, idempotency_keys"


def _db_available():
    try:
        psycopg.connect(TEST_DB, connect_timeout=2).close()
        return True
    except psycopg.OperationalError:
        return False


pytestmark = pytest.mark.skipif(not _db_available(), reason="test database not reachable")


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    # Build the schema with the real migrations, exactly like docker compose does.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": TEST_DB},
        check=True,
    )


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    # Every test starts from empty tables and talks only to the test database.
    monkeypatch.setattr(db, "DATABASE_URL", TEST_DB)
    # Queue (Redis) is the core module: here everyone is admitted by default.
    monkeypatch.setattr(queue_service, "is_admitted", lambda drop_id, user_id: True)
    monkeypatch.setattr(queue_service, "leave_queue", lambda drop_id, user_id: True)
    with psycopg.connect(TEST_DB) as conn:
        conn.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")


def sql(query, params=()):
    with psycopg.connect(TEST_DB) as conn:
        cur = conn.execute(query, params)
        return cur.fetchall() if cur.description else None


def make_users(n):
    rows = sql(
        "INSERT INTO users (email, password_hash) "
        "SELECT 'user' || g || '@test.com', 'x' FROM generate_series(1, %s) g "
        "RETURNING id",
        (n,),
    )
    return [r[0] for r in rows]


def make_drop(seats=10, status="open", starts_in="-1 hour", max_per_user=4):
    admin = sql(
        "INSERT INTO users (email, password_hash, role) "
        "VALUES ('admin@test.com', 'x', 'admin') "
        "ON CONFLICT (email) DO UPDATE SET role = 'admin' RETURNING id"
    )[0][0]
    drop_id = sql(
        "INSERT INTO drops (title, city, starts_at, ends_at, status, max_per_user, created_by) "
        "VALUES ('Test drop', 'Almaty', now() + %s::interval, "
        "now() + %s::interval + interval '3 hours', %s, %s, %s) RETURNING id",
        (starts_in, starts_in, status, max_per_user, admin),
    )[0][0]
    tier_id = sql(
        "INSERT INTO ticket_tiers (drop_id, name, price_cents, total_qty, available_qty) "
        "VALUES (%s, 'GA', 1000, %s, %s) RETURNING id",
        (drop_id, seats, seats),
    )[0][0]
    return drop_id, tier_id


def available(tier_id):
    return sql("SELECT available_qty FROM ticket_tiers WHERE id = %s", (tier_id,))[0][0]


def status_of(fn, *args):
    try:
        return fn(*args)[0]
    except ServiceError as e:
        return e.status_code


# ---------- hold ----------

def test_hold_reserves_seats_and_creates_pending_order():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=10)

    code, body = orders_service.create_hold(user, drop_id, tier_id, 2, "k1")

    assert code == 201
    assert body["total_cents"] == 2000
    assert available(tier_id) == 8
    assert sql("SELECT status FROM orders WHERE id = %s", (body["order_id"],))[0][0] == "pending"


def test_hold_sold_out_returns_409_and_stock_unchanged():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=1)

    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 2, "k1") == 409
    assert available(tier_id) == 1


def test_hold_before_sales_window_returns_409():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(status="scheduled", starts_in="3 days")
    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 1, "k1") == 409


def test_hold_on_drop_closed_by_admin_returns_409():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(status="closed")
    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 1, "k1") == 409


def test_scheduled_drop_opens_by_time_without_a_worker():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(status="scheduled", starts_in="-1 minute")
    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 1, "k1") == 201


def test_hold_with_tier_from_other_drop_returns_404():
    (user,) = make_users(1)
    drop_a, _ = make_drop()
    _, tier_b = make_drop()
    assert status_of(orders_service.create_hold, user, drop_a, tier_b, 1, "k1") == 404


def test_per_user_limit():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=10, max_per_user=4)

    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 3, "k1") == 201
    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 2, "k2") == 409
    assert available(tier_id) == 7


# ---------- concurrency ----------

def test_100_concurrent_holds_on_10_seats_sell_exactly_10():
    users = make_users(100)
    drop_id, tier_id = make_drop(seats=10)

    def attempt(user):
        return status_of(orders_service.create_hold, user, drop_id, tier_id, 1, f"key-{user}")

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(attempt, users))

    assert results.count(201) == 10
    assert results.count(409) == 90
    assert available(tier_id) == 0
    assert sql("SELECT count(*) FROM holds")[0][0] == 10


def test_concurrent_holds_of_one_user_respect_the_limit():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=10, max_per_user=4)

    def attempt(i):
        return status_of(orders_service.create_hold, user, drop_id, tier_id, 1, f"key-{i}")

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, range(10)))

    assert results.count(201) == 4
    assert available(tier_id) == 6


# ---------- idempotency ----------

def test_retry_with_same_key_returns_same_response_and_one_hold():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=10)

    first = orders_service.create_hold(user, drop_id, tier_id, 2, "retry-key")
    second = orders_service.create_hold(user, drop_id, tier_id, 2, "retry-key")

    assert first == second
    assert sql("SELECT count(*) FROM holds")[0][0] == 1
    assert available(tier_id) == 8


def test_same_key_with_different_body_returns_422():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=10)

    orders_service.create_hold(user, drop_id, tier_id, 1, "k")
    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 2, "k") == 422


def test_concurrent_requests_with_same_key_create_one_hold():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=10)

    def attempt(_):
        return orders_service.create_hold(user, drop_id, tier_id, 1, "same-key")

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(20)))

    assert all(r == results[0] for r in results)
    assert sql("SELECT count(*) FROM holds")[0][0] == 1
    assert available(tier_id) == 9


def test_failed_request_does_not_store_key_so_retry_runs_again():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=1)

    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 2, "k") == 409
    assert sql("SELECT count(*) FROM idempotency_keys")[0][0] == 0


# ---------- queue integration ----------

def test_user_not_admitted_from_queue_gets_403_and_no_seats_taken(monkeypatch):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    monkeypatch.setattr(queue_service, "is_admitted", lambda d, u: False)

    assert status_of(orders_service.create_hold, user, drop_id, tier_id, 1, "k") == 403
    assert available(tier_id) == 5
    assert sql("SELECT count(*) FROM idempotency_keys")[0][0] == 0


def test_successful_hold_leaves_the_queue(monkeypatch):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    left = []
    monkeypatch.setattr(queue_service, "leave_queue", lambda d, u: left.append((d, u)))

    orders_service.create_hold(user, drop_id, tier_id, 1, "k")
    orders_service.create_hold(user, drop_id, tier_id, 1, "k")  # retry

    assert left == [(drop_id, user)]


def test_retry_after_leaving_queue_still_returns_stored_response(monkeypatch):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    first = orders_service.create_hold(user, drop_id, tier_id, 1, "k")
    monkeypatch.setattr(queue_service, "is_admitted", lambda d, u: False)

    assert orders_service.create_hold(user, drop_id, tier_id, 1, "k") == first


def test_redis_error_on_leave_does_not_fail_committed_hold(monkeypatch):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()

    def broken(d, u):
        raise redis.exceptions.ConnectionError("down")

    monkeypatch.setattr(queue_service, "leave_queue", broken)

    assert orders_service.create_hold(user, drop_id, tier_id, 1, "k")[0] == 201
    assert available(tier_id) == 9


# ---------- pay ----------

def _hold(user, drop_id, tier_id, qty=1, key="k"):
    return orders_service.create_hold(user, drop_id, tier_id, qty, key)[1]["order_id"]


def test_pay_marks_order_paid():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    order_id = _hold(user, drop_id, tier_id)

    code, body = orders_service.pay_order(user, order_id)

    assert code == 200 and body["status"] == "paid"
    assert sql("SELECT status FROM holds")[0][0] == "converted"


def test_paying_twice_returns_same_payment():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    order_id = _hold(user, drop_id, tier_id)

    first = orders_service.pay_order(user, order_id)
    second = orders_service.pay_order(user, order_id)

    assert first == second
    assert sql("SELECT count(*) FROM payments")[0][0] == 1


def test_concurrent_pay_creates_one_payment():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    order_id = _hold(user, drop_id, tier_id)

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda _: orders_service.pay_order(user, order_id), range(10)))

    assert all(r[0] == 200 for r in results)
    assert sql("SELECT count(*) FROM payments")[0][0] == 1


def test_pay_expired_hold_returns_409_and_releases_seats():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    order_id = _hold(user, drop_id, tier_id, qty=2)
    sql("UPDATE holds SET created_at = now() - interval '10 minutes', "
        "expires_at = now() - interval '5 minutes'")

    code, _ = orders_service.pay_order(user, order_id)

    assert code == 409
    assert available(tier_id) == 5
    assert sql("SELECT status FROM orders")[0][0] == "cancelled"


def test_other_user_cannot_pay_my_order():
    owner, stranger = make_users(2)
    drop_id, tier_id = make_drop()
    order_id = _hold(owner, drop_id, tier_id)
    assert status_of(orders_service.pay_order, stranger, order_id) == 404


# ---------- cancel ----------

def test_cancel_pending_order_returns_seats():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    order_id = _hold(user, drop_id, tier_id, qty=2)

    code, body = orders_service.cancel_order(user, order_id)

    assert code == 200 and body["status"] == "cancelled"
    assert available(tier_id) == 5


def test_cancel_paid_order_while_drop_open_is_refunded():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    order_id = _hold(user, drop_id, tier_id, qty=2)
    orders_service.pay_order(user, order_id)

    code, body = orders_service.cancel_order(user, order_id)

    assert code == 200 and body["status"] == "refunded"
    assert available(tier_id) == 5
    assert sql("SELECT status FROM payments")[0][0] == "refunded"


def test_cancel_paid_order_after_sales_ended_returns_409():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    order_id = _hold(user, drop_id, tier_id, qty=2)
    orders_service.pay_order(user, order_id)
    sql("UPDATE drops SET starts_at = now() - interval '2 days', "
        "ends_at = now() - interval '1 minute' WHERE id = %s", (drop_id,))

    assert status_of(orders_service.cancel_order, user, order_id) == 409
    assert available(tier_id) == 3


# ---------- database constraints ----------

def test_stock_can_never_go_negative():
    _, tier_id = make_drop(seats=1)
    with pytest.raises(psycopg.errors.CheckViolation):
        sql("UPDATE ticket_tiers SET available_qty = -1 WHERE id = %s", (tier_id,))


def test_order_cannot_have_two_successful_payments():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    order_id = _hold(user, drop_id, tier_id)
    orders_service.pay_order(user, order_id)
    with pytest.raises(psycopg.errors.UniqueViolation):
        sql("INSERT INTO payments (order_id, amount_cents, status, provider_ref) "
            "VALUES (%s, 1000, 'succeeded', 'dup')", (order_id,))


# ---------- HTTP layer ----------

@pytest.fixture
def client():
    return TestClient(main.app)


def auth(user_id):
    return {"Authorization": f"Bearer {security.create_token(user_id, 'user')}"}


def test_http_hold_requires_idempotency_key(client):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    r = client.post(f"/drops/{drop_id}/hold", json={"tier_id": tier_id, "qty": 1},
                    headers=auth(user))
    assert r.status_code == 400


def test_http_full_flow(client):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop()
    headers = {**auth(user), "Idempotency-Key": "http-1"}

    r = client.post(f"/drops/{drop_id}/hold", json={"tier_id": tier_id, "qty": 1},
                    headers=headers)
    assert r.status_code == 201
    order_id = r.json()["order_id"]

    assert client.post(f"/orders/{order_id}/pay", headers=auth(user)).status_code == 200
    r = client.delete(f"/orders/{order_id}", headers=auth(user))
    assert r.status_code == 200 and r.json()["status"] == "refunded"


@pytest.mark.parametrize("error", [redis.exceptions.ConnectionError, redis.exceptions.TimeoutError])
def test_http_returns_503_when_queue_is_down(client, monkeypatch, error):
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)

    def broken(d, u):
        raise error("redis down")

    monkeypatch.setattr(queue_service, "is_admitted", broken)
    r = client.post(f"/drops/{drop_id}/hold", json={"tier_id": tier_id, "qty": 1},
                    headers={**auth(user), "Idempotency-Key": "q"})
    assert r.status_code == 503
    assert available(tier_id) == 5


def test_http_returns_503_when_database_is_down(client, monkeypatch):
    (user,) = make_users(1)
    headers = auth(user)
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://ticket:ticket@localhost:1/nope?connect_timeout=2")
    r = client.post("/orders/1/pay", headers=headers)
    assert r.status_code == 503