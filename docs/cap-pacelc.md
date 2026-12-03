# CAP / PACELC Trade-off

## Classification

- **CAP:** CP — under a network partition we keep consistency and give up availability.
- **PACELC:** **PC/EC** — on Partition choose Consistency; Else (normal operation) choose Consistency over latency.

## Why CP

Selling the same seat twice is **irreversible**: two people paid for one seat and one of them is turned away at the door. Refusing a request is **recoverable**: the client simply retries. So for ticket sales a `503` is always better than an oversell.

## Topology

- 2 stateless backend replicas behind nginx.
- **One PostgreSQL primary is the single source of truth** for stock, holds, orders and payments.
- Redis holds the waiting queue (core module). It is **never** the source of truth for stock.

## Partition (P): what happens on failures

| Failure | Behaviour |
|---|---|
| Backend cannot reach PostgreSQL | `psycopg.OperationalError` → API returns **503 Database unavailable**. Nothing is sold without the database. |
| Backend cannot reach Redis (queue) | `redis.ConnectionError` / `TimeoutError` → **503 Queue unavailable**. Nobody can buy without passing the queue check. |
| PostgreSQL restarts in the middle of a purchase | The open transaction is rolled back atomically. No half-created hold/order. The client retries with the same `Idempotency-Key`. |
| Backend replica is killed in the middle of a request | Uncommitted transaction → rolled back. Committed but response lost → retry with the same key returns the stored response, no duplicate. |

## Else (E): latency vs consistency

- Every read/write that decides a sale goes to the **primary** inside a transaction. No read replicas or caches for stock.
- Cost: the `ticket_tiers` row of a hot drop is a **serialization point**. Concurrent buyers wait for its row lock. We accept this extra latency.

## Concurrency control

- **Isolation level: READ COMMITTED** (PostgreSQL default).
- **No overselling:** stock is decremented with one atomic conditional update:
  ```sql
  UPDATE ticket_tiers
  SET available_qty = available_qty - :qty
  WHERE id = :tier_id AND available_qty >= :qty
  RETURNING price_cents;
  ```
  The second transaction waits for the row lock, then PostgreSQL **re-checks the WHERE condition on the newest row version**. If no row is returned → `409 Sold out`. That is why SERIALIZABLE is not needed.
- **Per-user limit:** `pg_advisory_xact_lock(user_id, drop_id)` serializes requests of one user for one drop, so two parallel requests cannot both pass the limit check.
- **Pay / cancel:** `SELECT ... FOR UPDATE OF orders, holds` — a second concurrent payment waits and then sees `paid`.
- **Deadlock prevention:** locks are always taken in the order **order → hold → ticket tier**.
- **Database constraints (last line of defence):** `CHECK (available_qty >= 0)`, `UNIQUE (hold_id)` in orders, partial unique index "one succeeded payment per order", `UNIQUE (user_id, key)` for idempotency keys.

## Idempotency

1. `POST /drops/{id}/hold` requires an `Idempotency-Key` header.
2. In the **same transaction** as the purchase we run `INSERT INTO idempotency_keys ... ON CONFLICT (user_id, key) DO NOTHING`.
3. New key → execute the purchase and store the response (`status_code`, `response_body`) before commit.
4. Existing key, same request → return the stored response. Same key, different body → `422`.
5. If a request with the same key is running right now, the second INSERT **waits on the unique index** until the first commits (→ returns stored response) or rolls back (→ executes normally).
6. The idempotency key is checked **before** the queue admission check, so a retry still gets the stored response after the user has left the queue.
7. `POST /orders/{id}/pay` is idempotent by state: paying a `paid` order returns the existing payment.

## Anomalies we accept

1. **Stale stock in listings.** `GET /drops` reads without locks, so a user may see "3 left" and still get `409`. The final check is always the conditional `UPDATE`.
2. **Delayed release of expired holds.** The worker releases expired holds periodically, so seats can be unavailable for a few seconds after expiry. This affects liveness, not safety. `pay` also checks expiry itself.
3. **Drop closed during a hold.** Drop status is read without a lock, so a hold that started just before the admin closed the drop may still succeed.
4. **Timeout ambiguity.** The client may not know whether its request succeeded. Solved by retrying with the same `Idempotency-Key`.
5. **Failed requests are not cached.** A `409 Sold out` is rolled back together with its key, so a retry runs again (and may succeed if seats were released).
6. **Queue slot not freed.** If Redis fails right after a successful hold, `leave_queue` is skipped: the purchase stays valid, the user just keeps a slot in the admission window.

## Anomalies we prevent

Lost update on stock, overselling, double hold on retry, double payment, exceeding the per-user limit with parallel requests, buying without passing the queue.

## Evidence (tests in `backend/tests/test_storage.py`)

- `test_100_concurrent_holds_on_10_seats_sell_exactly_10`
- `test_concurrent_holds_of_one_user_respect_the_limit`
- `test_concurrent_requests_with_same_key_create_one_hold`
- `test_concurrent_pay_creates_one_payment`
- `test_retry_after_leaving_queue_still_returns_stored_response`
- `test_http_returns_503_when_queue_is_down`
- `test_http_returns_503_when_database_is_down`
- Test log: `reports/storage-tests.txt` (125 passed, 96% coverage)