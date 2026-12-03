
import fakeredis
import pytest
import redis

import queue_service
from queue_service import QueueService


@pytest.fixture
def fake(monkeypatch):
    client = fakeredis.FakeRedis(
        decode_responses=True
    )

    monkeypatch.setattr(
        queue_service,
        "get_redis",
        lambda: client,
    )

    monkeypatch.setattr(
        queue_service,
        "ADMISSION_WINDOW",
        2,
    )

    return QueueService(client)


def test_user_not_in_queue_is_not_admitted(fake):
    assert queue_service.is_admitted(1, 101) is False


def test_users_inside_window_are_admitted(fake):
    fake.join_queue(1, 101)
    fake.join_queue(1, 102)

    assert queue_service.is_admitted(1, 101) is True
    assert queue_service.is_admitted(1, 102) is True


def test_user_outside_window_is_not_admitted(fake):
    for user in (101, 102, 103):
        fake.join_queue(1, user)

    assert queue_service.is_admitted(1, 103) is False


def test_leaving_queue_admits_next_user(fake):
    for user in (101, 102, 103):
        fake.join_queue(1, user)

    assert queue_service.leave_queue(1, 101) is True
    assert queue_service.is_admitted(1, 103) is True


def test_admission_is_per_drop(fake):
    fake.join_queue(1, 101)

    assert queue_service.is_admitted(2, 101) is False



@pytest.mark.parametrize(
    "error_type",
    [
        redis.exceptions.ConnectionError,
        redis.exceptions.TimeoutError,
    ],
)
def test_redis_down_raises_instead_of_admitting(
    monkeypatch,
    error_type,
):
    broken = fakeredis.FakeRedis(
        decode_responses=True
    )

    def raise_error(*args, **kwargs):
        raise error_type("Redis unavailable")

    monkeypatch.setattr(
        broken,
        "zrank",
        raise_error,
    )

    monkeypatch.setattr(
        queue_service,
        "get_redis",
        lambda: broken,
    )

    with pytest.raises(error_type):
        queue_service.is_admitted(1, 101)

