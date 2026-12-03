from db import get_conn


def _to_user(row):
    if row is None:
        return None
    return {"id": row[0], "email": row[1], "password_hash": row[2], "role": row[3]}


def create_user(email, password_hash, role="user"):
    with get_conn() as conn:
        row = conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, %s) "
            "ON CONFLICT (email) DO NOTHING "
            "RETURNING id, email, password_hash, role",
            (email, password_hash, role),
        ).fetchone()
    user = _to_user(row)
    if user:
        user.pop("password_hash")
    return user


def get_by_email(email):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, email, password_hash, role FROM users WHERE email = %s",
            (email,),
        ).fetchone()
    return _to_user(row)


def get_by_id(user_id):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, email, password_hash, role FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    return _to_user(row)