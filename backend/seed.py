"""Seed data: one admin and two test drops. Safe to run many times."""
import os

import security
from db import get_conn

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin12345!")


def seed():
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'admin') "
            "ON CONFLICT (email) DO NOTHING",
            (ADMIN_EMAIL, security.hash_password(ADMIN_PASSWORD)),
        )
        admin_id = conn.execute(
            "SELECT id FROM users WHERE email = %s", (ADMIN_EMAIL,)
        ).fetchone()[0]

        # Drops have no natural unique key, so only seed an empty table.
        if conn.execute("SELECT count(*) FROM drops").fetchone()[0] > 0:
            print("seed: drops already exist, skipping")
            return

        drops = [
            # (title, city, status, starts in, tiers)
            ("Winter Rave", "Almaty", "open", "-1 hour",
             [("GA", 15000, 10), ("VIP", 40000, 3)]),
            ("Jazz Night", "Astana", "scheduled", "14 days",
             [("Standard", 8000, 50)]),
        ]
        for title, city, status, starts_in, tiers in drops:
            drop_id = conn.execute(
                "INSERT INTO drops (title, city, status, starts_at, ends_at, created_by) "
                "VALUES (%s, %s, %s, now() + %s::interval, "
                "now() + %s::interval + interval '7 days', %s) RETURNING id",
                (title, city, status, starts_in, starts_in, admin_id),
            ).fetchone()[0]
            for name, price, qty in tiers:
                conn.execute(
                    "INSERT INTO ticket_tiers "
                    "(drop_id, name, price_cents, total_qty, available_qty) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (drop_id, name, price, qty, qty),
                )
        print("seed: admin and test drops created")


if __name__ == "__main__":
    seed()