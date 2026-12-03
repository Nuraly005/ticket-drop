"""Module 4: admin endpoints + /me/tickets."""
import pytest
from test_storage import (
    _db_available, clean_db, migrated_db, make_drop, make_users, sql, auth, client,
)
import security

pytestmark = pytest.mark.skipif(not _db_available(), reason="test database not reachable")

def test_me_tickets_returns_only_my_orders(client):
    (me, other) = make_users(2)
    drop_id, tier_id = make_drop(seats=10)
    headers = {**auth(me), "Idempotency-Key": "me-1"}
    r = client.post(f"/drops/{drop_id}/hold", json={"tier_id": tier_id, "qty": 2}, headers=headers)
    assert r.status_code == 201
    mine = client.get("/me/tickets", headers=auth(me))
    assert mine.status_code == 200 and len(mine.json()) == 1
    assert mine.json()[0]["qty"] == 2
    theirs = client.get("/me/tickets", headers=auth(other))
    assert theirs.status_code == 200 and theirs.json() == []

def test_me_tickets_requires_auth(client):
    assert client.get("/me/tickets").status_code == 401

def test_admin_stats_requires_admin(client):
    (user,) = make_users(1)
    assert client.get("/admin/stats", headers=auth(user)).status_code == 403

def test_admin_stats_returns_numbers(client):
    (admin_user,) = make_users(1)
    sql("UPDATE users SET role = 'admin' WHERE id = %s", (admin_user,))
    headers = {"Authorization": f"Bearer {security.create_token(admin_user, 'admin')}"}
    r = client.get("/admin/stats", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["users"] >= 1
    assert "revenue_cents" in body

def test_close_drop_by_admin(client):
    (admin_user,) = make_users(1)
    sql("UPDATE users SET role = 'admin' WHERE id = %s", (admin_user,))
    headers = {"Authorization": f"Bearer {security.create_token(admin_user, 'admin')}"}
    drop_id, _ = make_drop(status="open")
    r = client.post(f"/admin/drops/{drop_id}/close", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "closed"
    again = client.post(f"/admin/drops/{drop_id}/close", headers=headers)
    assert again.status_code == 409

def test_close_drop_unknown_returns_404(client):
    (admin_user,) = make_users(1)
    sql("UPDATE users SET role = 'admin' WHERE id = %s", (admin_user,))
    headers = {"Authorization": f"Bearer {security.create_token(admin_user, 'admin')}"}
    assert client.post("/admin/drops/999999/close", headers=headers).status_code == 404
