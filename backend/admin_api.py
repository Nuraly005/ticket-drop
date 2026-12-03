"""Module 4: /me/tickets, /admin/stats, /admin/drops/{id}/close."""
from fastapi import APIRouter, Depends, HTTPException

from db import get_conn
from deps import current_user, require_admin

router = APIRouter()

@router.get("/me/tickets")
def my_tickets(user: dict = Depends(current_user)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT o.id, o.status, o.total_cents, "
            "       h.id, h.qty, h.status, h.expires_at, "
            "       t.id, t.name, t.drop_id, d.title "
            "FROM orders o "
            "JOIN holds h ON h.id = o.hold_id "
            "JOIN ticket_tiers t ON t.id = h.tier_id "
            "JOIN drops d ON d.id = t.drop_id "
            "WHERE h.user_id = %s "
            "ORDER BY o.created_at DESC",
            (user["id"],),
        ).fetchall()
    return [
        {
            "order_id": r[0], "order_status": r[1], "total_cents": r[2],
            "hold_id": r[3], "qty": r[4], "hold_status": r[5],
            "expires_at": r[6].isoformat() if r[6] else None,
            "tier_id": r[7], "tier_name": r[8],
            "drop_id": r[9], "drop_title": r[10],
        }
        for r in rows
    ]

@router.get("/admin/stats")
def admin_stats(admin: dict = Depends(require_admin)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT "
            "(SELECT count(*) FROM users), "
            "(SELECT count(*) FROM drops), "
            "(SELECT count(*) FROM drops WHERE status = 'open'), "
            "(SELECT COALESCE(SUM(total_qty - available_qty), 0) FROM ticket_tiers), "
            "(SELECT count(*) FROM holds WHERE status = 'active'), "
            "(SELECT count(*) FROM holds WHERE status = 'expired'), "
            "(SELECT count(*) FROM orders WHERE status = 'paid'), "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM payments WHERE status = 'succeeded'), "
            "(SELECT count(*) FROM orders WHERE status = 'refunded')"
        ).fetchone()
    keys = [
        "users", "drops", "open_drops", "tickets_taken",
        "active_holds", "expired_holds", "paid_orders", "revenue_cents", "refunds",
    ]
    return dict(zip(keys, row))

@router.post("/admin/drops/{drop_id}/close")
def close_drop(drop_id: int, admin: dict = Depends(require_admin)):
    with get_conn() as conn:
        row = conn.execute(
            "UPDATE drops SET status = 'closed' "
            "WHERE id = %s AND status <> 'closed' "
            "RETURNING id, title",
            (drop_id,),
        ).fetchone()
        if row is None:
            exists = conn.execute("SELECT 1 FROM drops WHERE id = %s", (drop_id,)).fetchone()
            if exists is None:
                raise HTTPException(status_code=404, detail="Drop not found")
            raise HTTPException(status_code=409, detail="Drop already closed")
        return {"id": row[0], "title": row[1], "status": "closed"}
