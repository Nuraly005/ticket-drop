import os
import psycopg

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://ticket:ticket@localhost:5432/ticketdrop"
)


def get_conn():
    return psycopg.connect(DATABASE_URL)


def init_db():
    # TEMPORARY bootstrap until Alembic migrations exist (owner: storage module).
    # The advisory lock stops two replicas from creating the table at the same time.
    with get_conn() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(42)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )