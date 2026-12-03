import os
import psycopg

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://ticket:ticket@localhost:5432/ticketdrop"
)


def get_conn():
    return psycopg.connect(DATABASE_URL)
