import os

from alembic import context
from sqlalchemy import create_engine

# Alembic talks to Postgres through SQLAlchemy; the app itself uses plain psycopg.
url = os.getenv(
    "DATABASE_URL", "postgresql://ticket:ticket@localhost:5432/ticketdrop"
).replace("postgresql://", "postgresql+psycopg://", 1)


def run_migrations_online():
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()