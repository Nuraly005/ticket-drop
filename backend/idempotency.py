"""Idempotency keys: the same key + same request returns the stored response."""
import hashlib
import json

from psycopg.types.json import Jsonb


class ServiceError(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        self.detail = detail


def request_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def begin(conn, user_id, key, endpoint, payload):
    """Claim the key inside the caller's transaction.

    Returns None if this request is new and should be executed,
    or (status_code, body) if it was already executed before.
    If another request with the same key is running right now, the INSERT
    waits on the unique index until that transaction commits or rolls back.
    """
    h = request_hash(payload)
    row = conn.execute(
        "INSERT INTO idempotency_keys (user_id, key, endpoint, request_hash) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (user_id, key) DO NOTHING RETURNING id",
        (user_id, key, endpoint, h),
    ).fetchone()
    if row is not None:
        return None

    saved = conn.execute(
        "SELECT endpoint, request_hash, status_code, response_body "
        "FROM idempotency_keys WHERE user_id = %s AND key = %s",
        (user_id, key),
    ).fetchone()
    if saved[0] != endpoint or saved[1] != h:
        raise ServiceError(422, "Idempotency-Key was already used with a different request")
    return saved[2], saved[3]


def finish(conn, user_id, key, status_code, body):
    conn.execute(
        "UPDATE idempotency_keys SET status_code = %s, response_body = %s "
        "WHERE user_id = %s AND key = %s",
        (status_code, Jsonb(body), user_id, key),
    )