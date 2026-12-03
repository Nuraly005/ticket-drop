
from datetime import date

from psycopg.rows import dict_row

from db import get_conn
from schemas import DropCreate
from drop_service import DropStatus, get_drop_status


def create_drop(data: DropCreate, created_by: int) -> dict:
    """Create a ticket drop and its tiers in one transaction."""

    status = get_drop_status(
        data.starts_at,
        data.ends_at,
    )

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO drops (
                    title,
                    city,
                    starts_at,
                    ends_at,
                    status,
                    max_per_user,
                    created_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    data.title,
                    data.city,
                    data.starts_at,
                    data.ends_at,
                    status.value,
                    data.max_per_user,
                    created_by,
                ),
            )

            drop = cur.fetchone()
            tiers = []

            for tier in data.tiers:
                cur.execute(
                    """
                    INSERT INTO ticket_tiers (
                        drop_id,
                        name,
                        price_cents,
                        total_qty,
                        available_qty
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        drop["id"],
                        tier.name,
                        tier.price_cents,
                        tier.total_qty,
                        tier.total_qty,
                    ),
                )

                tiers.append(cur.fetchone())

            drop["tiers"] = tiers

            return drop


def get_drop_by_id(drop_id: int) -> dict | None:
    """Retrieve a drop with all its ticket tiers."""

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT *
                FROM drops
                WHERE id = %s
                """,
                (drop_id,),
            )

            drop = cur.fetchone()

            if drop is None:
                return None

            cur.execute(
                """
                SELECT *
                FROM ticket_tiers
                WHERE drop_id = %s
                ORDER BY id
                """,
                (drop_id,),
            )

            drop["tiers"] = cur.fetchall()

            return drop


def list_drops(
    city: str | None = None,
    status: DropStatus | None = None,
    drop_date: date | None = None,
) -> list[dict]:
    """List ticket drops with optional filters."""

    conditions = []
    params = []

    if city is not None:
        conditions.append("LOWER(city) = LOWER(%s)")
        params.append(city)

    if status is not None:
        conditions.append("status = %s")
        params.append(status.value)

    if drop_date is not None:
        conditions.append(
            "(starts_at AT TIME ZONE 'UTC')::date = %s"
        )
        params.append(drop_date)

    query = "SELECT * FROM drops"

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY starts_at, id"

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)

            drops = cur.fetchall()

            if not drops:
                return []

            drop_ids = [drop["id"] for drop in drops]

            cur.execute(
                """
                SELECT *
                FROM ticket_tiers
                WHERE drop_id = ANY(%s)
                ORDER BY id
                """,
                (drop_ids,),
            )

            tiers = cur.fetchall()

            tiers_by_drop = {
                drop_id: []
                for drop_id in drop_ids
            }

            for tier in tiers:
                tiers_by_drop[tier["drop_id"]].append(tier)

            for drop in drops:
                drop["tiers"] = tiers_by_drop[drop["id"]]

            return drops
