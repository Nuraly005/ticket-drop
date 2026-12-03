
from datetime import datetime, timezone
from unittest.mock import Mock

import fakeredis
import psycopg
import pytest
import redis

from fastapi import FastAPI, HTTPException, Header
from fastapi.testclient import TestClient

import drops_repo

from drops_router import (
    create_drops_router,
    get_queue_service,
)

from drop_service import DropStatus
from queue_service import QueueService


@pytest.fixture
def drop_payload():
    return {
        "title": "Winter Rave",
        "city": "Almaty",
        "starts_at": "2099-12-10T10:00:00Z",
        "ends_at": "2099-12-10T14:00:00Z",
        "max_per_user": 4,
        "tiers": [
            {
                "name": "VIP",
                "price_cents": 40000,
                "total_qty": 20,
            }
        ],
    }


@pytest.fixture
def drop_record(drop_payload):
    return {
        **drop_payload,
        "id": 1,
        "status": "open",
        "created_by": 1,
        "created_at": datetime.now(timezone.utc),
        "tiers": [
            {
                **drop_payload["tiers"][0],
                "id": 1,
                "drop_id": 1,
                "available_qty": 20,
            }
        ],
    }


@pytest.fixture
def api(monkeypatch, drop_record):
    app = FastAPI()

    def current_user(
        authorization: str | None = Header(default=None),
    ):
        if authorization == "Bearer admin":
            return {"id": 1, "role": "admin"}

        if authorization == "Bearer user":
            return {"id": 2, "role": "user"}

        if authorization == "Bearer user2":
            return {"id": 3, "role": "user"}

        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
        )

    def require_admin(
        authorization: str | None = Header(default=None),
    ):
        user = current_user(authorization)

        if user["role"] != "admin":
            raise HTTPException(
                status_code=403,
                detail="Admin access required",
            )

        return user

    queue = QueueService(
        fakeredis.FakeRedis(decode_responses=True)
    )

    app.include_router(
        create_drops_router(
            current_user=current_user,
            require_admin=require_admin,
        )
    )

    app.dependency_overrides[get_queue_service] = (
        lambda: queue
    )

    repo = Mock()

    repo.create_drop.return_value = drop_record
    repo.list_drops.return_value = [drop_record]
    repo.get_drop_by_id.return_value = drop_record

    monkeypatch.setattr(
        drops_repo, "create_drop", repo.create_drop
    )

    monkeypatch.setattr(
        drops_repo, "list_drops", repo.list_drops
    )

    monkeypatch.setattr(
        drops_repo, "get_drop_by_id", repo.get_drop_by_id
    )

    return TestClient(app), repo, queue


ADMIN = {"Authorization": "Bearer admin"}
USER = {"Authorization": "Bearer user"}
USER2 = {"Authorization": "Bearer user2"}


# ---------- POST /drops ----------


def test_admin_can_create_drop(api, drop_payload):
    client, repo, _ = api

    response = client.post(
        "/drops",
        json=drop_payload,
        headers=ADMIN,
    )

    assert response.status_code == 201
    assert response.json()["id"] == 1
    assert response.json()["title"] == "Winter Rave"

    repo.create_drop.assert_called_once()

    assert (
        repo.create_drop.call_args.kwargs["created_by"]
        == 1
    )


def test_regular_user_cannot_create_drop(api, drop_payload):
    client, repo, _ = api

    response = client.post(
        "/drops",
        json=drop_payload,
        headers=USER,
    )

    assert response.status_code == 403
    repo.create_drop.assert_not_called()


def test_unauthorized_create_drop(api, drop_payload):
    client, repo, _ = api

    response = client.post(
        "/drops",
        json=drop_payload,
    )

    assert response.status_code == 401
    repo.create_drop.assert_not_called()


def test_create_drop_invalid_payload(api, drop_payload):
    client, repo, _ = api

    drop_payload["max_per_user"] = 0

    response = client.post(
        "/drops",
        json=drop_payload,
        headers=ADMIN,
    )

    assert response.status_code == 422
    repo.create_drop.assert_not_called()


def test_create_drop_database_unavailable(api, drop_payload):
    client, repo, _ = api

    repo.create_drop.side_effect = (
        psycopg.OperationalError("Database unavailable")
    )

    response = client.post(
        "/drops",
        json=drop_payload,
        headers=ADMIN,
    )

    assert response.status_code == 503


# ---------- GET /drops ----------


def test_list_drops_public(api):
    client, _, _ = api

    response = client.get("/drops")

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_list_drops_empty(api):
    client, repo, _ = api

    repo.list_drops.return_value = []

    response = client.get("/drops")

    assert response.status_code == 200
    assert response.json() == []


def test_list_drops_filters(api):
    client, repo, _ = api

    response = client.get(
        "/drops",
        params={
            "city": "Almaty",
            "status": "open",
            "date": "2026-12-10",
        },
    )

    assert response.status_code == 200

    kwargs = repo.list_drops.call_args.kwargs

    assert kwargs["city"] == "Almaty"
    assert kwargs["status"] == DropStatus.OPEN
    assert str(kwargs["drop_date"]) == "2026-12-10"


def test_invalid_status_filter(api):
    client, repo, _ = api

    response = client.get(
        "/drops?status=invalid"
    )

    assert response.status_code == 422
    repo.list_drops.assert_not_called()


def test_invalid_date_filter(api):
    client, repo, _ = api

    response = client.get(
        "/drops?date=invalid"
    )

    assert response.status_code == 422
    repo.list_drops.assert_not_called()


def test_list_drops_database_unavailable(api):
    client, repo, _ = api

    repo.list_drops.side_effect = (
        psycopg.OperationalError("Database unavailable")
    )

    response = client.get("/drops")

    assert response.status_code == 503


# ---------- POST /drops/{id}/queue/join ----------


def test_join_queue(api):
    client, _, _ = api

    response = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    assert response.status_code == 200
    assert response.json()["position"] == 1
    assert response.json()["user_id"] == 2


def test_join_queue_fifo(api):
    client, _, _ = api

    first = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    second = client.post(
        "/drops/1/queue/join",
        headers=USER2,
    )

    assert first.json()["position"] == 1
    assert second.json()["position"] == 2


def test_duplicate_queue_join(api):
    client, _, queue = api

    first = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    second = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["position"] == 1
    assert second.json()["position"] == 1
    assert queue.get_queue_size(1) == 1


def test_join_queue_unauthorized(api):
    client, _, _ = api

    response = client.post(
        "/drops/1/queue/join"
    )

    assert response.status_code == 401


def test_join_nonexistent_drop(api):
    client, repo, _ = api

    repo.get_drop_by_id.return_value = None

    response = client.post(
        "/drops/999/queue/join",
        headers=USER,
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "status",
    ["scheduled", "closed"],
)
def test_join_drop_not_open(api, status):
    client, repo, queue = api

    repo.get_drop_by_id.return_value = {
        "id": 1,
        "status": status,
    }

    response = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    assert response.status_code == 409
    assert queue.get_queue_size(1) == 0


def test_join_invalid_drop_id(api):
    client, _, _ = api

    response = client.post(
        "/drops/0/queue/join",
        headers=USER,
    )

    assert response.status_code == 422


def test_join_database_unavailable(api):
    client, repo, _ = api

    repo.get_drop_by_id.side_effect = (
        psycopg.OperationalError("Database unavailable")
    )

    response = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    assert response.status_code == 503


@pytest.mark.parametrize(
    "error_type",
    [
        redis.exceptions.ConnectionError,
        redis.exceptions.TimeoutError,
    ],
)
def test_join_redis_unavailable(
    api,
    monkeypatch,
    error_type,
):
    client, _, queue = api

    def fail(*args, **kwargs):
        raise error_type("Redis unavailable")

    monkeypatch.setattr(
        queue,
        "join_queue",
        fail,
    )

    response = client.post(
        "/drops/1/queue/join",
        headers=USER,
    )

    assert response.status_code == 503


# ---------- GET /drops/{id}/queue/position ----------


def test_get_queue_position(api):
    client, _, queue = api

    queue.join_queue(1, 2)

    response = client.get(
        "/drops/1/queue/position",
        headers=USER,
    )

    assert response.status_code == 200
    assert response.json()["position"] == 1
    assert response.json()["in_queue"] is True


def test_get_position_not_in_queue(api):
    client, _, _ = api

    response = client.get(
        "/drops/1/queue/position",
        headers=USER,
    )

    assert response.status_code == 200
    assert response.json()["position"] is None
    assert response.json()["in_queue"] is False


def test_get_position_after_queue_advances(api):
    client, _, queue = api

    queue.join_queue(1, 2)
    queue.join_queue(1, 3)

    queue.remove_user(1, 2)

    response = client.get(
        "/drops/1/queue/position",
        headers=USER2,
    )

    assert response.status_code == 200
    assert response.json()["position"] == 1


def test_position_unauthorized(api):
    client, _, _ = api

    response = client.get(
        "/drops/1/queue/position"
    )

    assert response.status_code == 401


def test_position_nonexistent_drop(api):
    client, repo, _ = api

    repo.get_drop_by_id.return_value = None

    response = client.get(
        "/drops/999/queue/position",
        headers=USER,
    )

    assert response.status_code == 404


def test_position_database_unavailable(api):
    client, repo, _ = api

    repo.get_drop_by_id.side_effect = (
        psycopg.OperationalError("Database unavailable")
    )

    response = client.get(
        "/drops/1/queue/position",
        headers=USER,
    )

    assert response.status_code == 503


@pytest.mark.parametrize(
    "error_type",
    [
        redis.exceptions.ConnectionError,
        redis.exceptions.TimeoutError,
    ],
)
def test_position_redis_unavailable(
    api,
    monkeypatch,
    error_type,
):
    client, _, queue = api

    def fail(*args, **kwargs):
        raise error_type("Redis unavailable")

    monkeypatch.setattr(
        queue,
        "get_position",
        fail,
    )

    response = client.get(
        "/drops/1/queue/position",
        headers=USER,
    )

    assert response.status_code == 503
