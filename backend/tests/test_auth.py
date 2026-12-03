import pytest
from fastapi.testclient import TestClient

import main
import security
import users_repo


@pytest.fixture
def client(monkeypatch):
    store = {}

    def create_user(email, password_hash, role="user"):
        if email in store:
            return None
        user_id = len(store) + 1
        store[email] = {
            "id": user_id,
            "email": email,
            "password_hash": password_hash,
            "role": role,
        }
        return {"id": user_id, "email": email, "role": role}

    def get_by_email(email):
        return store.get(email)

    def get_by_id(user_id):
        return next((u for u in store.values() if u["id"] == user_id), None)

    monkeypatch.setattr(users_repo, "create_user", create_user)
    monkeypatch.setattr(users_repo, "get_by_email", get_by_email)
    monkeypatch.setattr(users_repo, "get_by_id", get_by_id)
    return TestClient(main.app)


def register(client, email="user@example.com", password="password123"):
    return client.post("/auth/register", json={"email": email, "password": password})


def get_token(client, email="user@example.com", password="password123"):
    r = client.post("/auth/login", json={"email": email, "password": password})
    return r.json()["access_token"]


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_ok_and_hides_password(client):
    r = register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "user@example.com"
    assert body["role"] == "user"
    assert "password" not in body and "password_hash" not in body


def test_register_duplicate_email(client):
    register(client)
    assert register(client).status_code == 409


def test_register_invalid_email(client):
    assert register(client, email="not-an-email").status_code == 422


def test_register_short_password(client):
    assert register(client, password="123").status_code == 422


def test_login_ok(client):
    register(client)
    r = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "password123"}
    )
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"


def test_login_wrong_password(client):
    register(client)
    r = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "wrongpass1"}
    )
    assert r.status_code == 401


def test_me_with_token(client):
    register(client)
    r = client.get("/me", headers=auth_header(get_token(client)))
    assert r.status_code == 200
    assert r.json()["email"] == "user@example.com"


def test_me_without_token(client):
    assert client.get("/me").status_code in (401, 403)


def test_me_with_bad_token(client):
    r = client.get("/me", headers=auth_header("garbage"))
    assert r.status_code == 401


def test_admin_endpoint_forbidden_for_user(client):
    register(client)
    r = client.get("/admin/ping", headers=auth_header(get_token(client)))
    assert r.status_code == 403


def test_admin_endpoint_ok_for_admin(client):
    users_repo.create_user(
        "admin@example.com", security.hash_password("password123"), "admin"
    )
    token = get_token(client, "admin@example.com", "password123")
    r = client.get("/admin/ping", headers=auth_header(token))
    assert r.status_code == 200