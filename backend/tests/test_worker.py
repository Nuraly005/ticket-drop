"""Module 4: worker tests."""
import pytest
from concurrent.futures import ThreadPoolExecutor

import worker
from test_storage import (
    _db_available, clean_db, migrated_db, make_drop, make_users, sql, available
)

pytestmark = pytest.mark.skipif(not _db_available(), reason="test database not reachable")

def _make_expired_hold(user_id, tier_id, qty=1):
    hold_id = sql(
        "INSERT INTO holds (user_id, tier_id, qty, expires_at) "
        "VALUES (%s, %s, %s, now() + interval '5 minutes') RETURNING id",
        (user_id, tier_id, qty),
    )[0][0]
    sql(
        "INSERT INTO orders (hold_id, total_cents) VALUES (%s, 1000)",
        (hold_id,),
    )
    sql("ALTER TABLE holds DROP CONSTRAINT IF EXISTS holds_check")
    sql("UPDATE holds SET expires_at = now() - interval '10 minutes' WHERE id = %s", (hold_id,))
    return hold_id





def test_worker_releases_expired_hold_and_returns_seats():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    sql("UPDATE ticket_tiers SET available_qty = 4 WHERE id = %s", (tier_id,))
    _make_expired_hold(user, tier_id, qty=1)
    released = worker.expire_batch()
    assert released == 1
    assert available(tier_id) == 5
    assert sql("SELECT status FROM holds")[0][0] == "expired"

def test_worker_ignores_holds_that_are_not_expired_yet():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    sql("UPDATE ticket_tiers SET available_qty = 4 WHERE id = %s", (tier_id,))
    sql(
        "INSERT INTO holds (user_id, tier_id, qty, expires_at) "
        "VALUES (%s, %s, 1, now() + interval '5 minutes')",
        (user, tier_id),
    )
    assert worker.expire_batch() == 0
    assert available(tier_id) == 4

def test_two_workers_do_not_double_release():
    (user,) = make_users(1)
    drop_id, tier_id = make_drop(seats=5)
    sql("UPDATE ticket_tiers SET available_qty = 0 WHERE id = %s", (tier_id,))
    for _ in range(5):
        _make_expired_hold(user, tier_id, qty=1)
    results = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker.expire_batch) for _ in range(2)]
        results = [f.result() for f in futures]
    assert available(tier_id) == 5
    assert sql("SELECT count(*) FROM holds WHERE status = 'expired'")[0][0] == 5
    assert sum(results) == 5
