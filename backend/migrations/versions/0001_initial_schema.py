"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Same columns as the old bootstrap table, so users_repo.py keeps working.
    op.execute("""
        CREATE TABLE users (
            id            SERIAL PRIMARY KEY,
            email         TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role          TEXT NOT NULL DEFAULT 'user'
                          CHECK (role IN ('user', 'admin')),
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE TABLE drops (
            id           SERIAL PRIMARY KEY,
            title        TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
            city         TEXT NOT NULL,
            starts_at    TIMESTAMPTZ NOT NULL,
            ends_at      TIMESTAMPTZ NOT NULL,
            status       TEXT NOT NULL DEFAULT 'scheduled'
                         CHECK (status IN ('scheduled', 'open', 'closed')),
            max_per_user INT NOT NULL DEFAULT 4 CHECK (max_per_user > 0),
            created_by   INT NOT NULL REFERENCES users(id),
            created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (ends_at > starts_at)
        )
    """)
    # GET /drops filters by status, city and date.
    op.execute("CREATE INDEX ix_drops_status_starts_at ON drops (status, starts_at)")
    op.execute("CREATE INDEX ix_drops_city ON drops (city)")

    op.execute("""
        CREATE TABLE ticket_tiers (
            id            SERIAL PRIMARY KEY,
            drop_id       INT NOT NULL REFERENCES drops(id) ON DELETE CASCADE,
            name          TEXT NOT NULL,
            price_cents   INT NOT NULL CHECK (price_cents >= 0),
            total_qty     INT NOT NULL CHECK (total_qty > 0),
            available_qty INT NOT NULL,
            UNIQUE (drop_id, name),
            -- last line of defence against overselling
            CHECK (available_qty >= 0 AND available_qty <= total_qty)
        )
    """)
    op.execute("CREATE INDEX ix_ticket_tiers_drop_id ON ticket_tiers (drop_id)")

    op.execute("""
        CREATE TABLE holds (
            id         SERIAL PRIMARY KEY,
            user_id    INT NOT NULL REFERENCES users(id),
            tier_id    INT NOT NULL REFERENCES ticket_tiers(id),
            qty        INT NOT NULL CHECK (qty > 0),
            status     TEXT NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'converted', 'expired', 'released')),
            expires_at TIMESTAMPTZ NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (expires_at > created_at)
        )
    """)
    # Worker query: active holds whose expires_at has passed.
    op.execute("""
        CREATE INDEX ix_holds_active_expires_at
        ON holds (expires_at) WHERE status = 'active'
    """)
    # Per-user limit check and "my tickets".
    op.execute("CREATE INDEX ix_holds_user_id ON holds (user_id)")
    op.execute("CREATE INDEX ix_holds_tier_id ON holds (tier_id)")

    op.execute("""
        CREATE TABLE orders (
            id          SERIAL PRIMARY KEY,
            hold_id     INT NOT NULL UNIQUE REFERENCES holds(id),
            status      TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'paid', 'cancelled', 'refunded')),
            -- price snapshot at purchase time, not derived from ticket_tiers
            total_cents INT NOT NULL CHECK (total_cents >= 0),
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_orders_status_created_at ON orders (status, created_at)")

    op.execute("""
        CREATE TABLE payments (
            id           SERIAL PRIMARY KEY,
            order_id     INT NOT NULL REFERENCES orders(id),
            amount_cents INT NOT NULL CHECK (amount_cents > 0),
            status       TEXT NOT NULL
                         CHECK (status IN ('succeeded', 'failed', 'refunded')),
            provider_ref TEXT NOT NULL UNIQUE,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # An order can have at most one successful payment.
    op.execute("""
        CREATE UNIQUE INDEX ux_payments_one_success_per_order
        ON payments (order_id) WHERE status = 'succeeded'
    """)
    op.execute("CREATE INDEX ix_payments_status_created_at ON payments (status, created_at)")

    op.execute("""
        CREATE TABLE idempotency_keys (
            id            BIGSERIAL PRIMARY KEY,
            user_id       INT NOT NULL REFERENCES users(id),
            key           TEXT NOT NULL CHECK (length(key) BETWEEN 1 AND 255),
            endpoint      TEXT NOT NULL,
            request_hash  TEXT NOT NULL,
            status_code   INT,
            response_body JSONB,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (user_id, key)
        )
    """)
    op.execute("CREATE INDEX ix_idempotency_keys_created_at ON idempotency_keys (created_at)")


def downgrade():
    for table in [
        "idempotency_keys",
        "payments",
        "orders",
        "holds",
        "ticket_tiers",
        "drops",
        "users",
    ]:
        op.execute(f"DROP TABLE IF EXISTS {table}")