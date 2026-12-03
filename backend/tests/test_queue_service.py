
from concurrent.futures import ThreadPoolExecutor

import fakeredis
import pytest

from queue_service import QueueService


@pytest.fixture
def queue():
    client = fakeredis.FakeRedis(
        decode_responses=True
    )
    return QueueService(client)


def test_first_user_position(queue):
    assert queue.join_queue(1, 101) == 1


def test_fifo_order(queue):
    assert queue.join_queue(1, 101) == 1
    assert queue.join_queue(1, 102) == 2
    assert queue.join_queue(1, 103) == 3


def test_duplicate_join(queue):
    queue.join_queue(1, 101)
    queue.join_queue(1, 102)

    assert queue.join_queue(1, 101) == 1
    assert queue.get_queue_size(1) == 2


def test_get_position(queue):
    queue.join_queue(1, 101)
    queue.join_queue(1, 102)

    assert queue.get_position(1, 102) == 2


def test_user_not_in_queue(queue):
    assert queue.get_position(1, 999) is None


def test_separate_drop_queues(queue):
    assert queue.join_queue(1, 101) == 1
    assert queue.join_queue(2, 102) == 1

    assert queue.get_queue_size(1) == 1
    assert queue.get_queue_size(2) == 1


def test_remove_user(queue):
    queue.join_queue(1, 101)

    assert queue.remove_user(1, 101) is True
    assert queue.get_position(1, 101) is None


def test_position_after_removal(queue):
    queue.join_queue(1, 101)
    queue.join_queue(1, 102)
    queue.join_queue(1, 103)

    queue.remove_user(1, 101)

    assert queue.get_position(1, 102) == 1
    assert queue.get_position(1, 103) == 2


def test_remove_missing_user(queue):
    assert queue.remove_user(1, 999) is False


def test_rejoin_after_removal(queue):
    queue.join_queue(1, 101)
    queue.join_queue(1, 102)

    queue.remove_user(1, 101)

    assert queue.join_queue(1, 101) == 2


def test_empty_queue(queue):
    assert queue.get_queue_size(1) == 0


@pytest.mark.parametrize(
    "drop_id,user_id",
    [(0, 101), (-1, 101), (1, 0), (1, -1)],
)
def test_invalid_ids(queue, drop_id, user_id):
    with pytest.raises(ValueError):
        queue.join_queue(drop_id, user_id)


def test_shared_queue_between_replicas():
    server = fakeredis.FakeServer()

    replica1 = QueueService(
        fakeredis.FakeRedis(server=server)
    )

    replica2 = QueueService(
        fakeredis.FakeRedis(server=server)
    )

    assert replica1.join_queue(1, 101) == 1
    assert replica2.join_queue(1, 102) == 2

    assert replica1.get_position(1, 102) == 2
    assert replica2.get_position(1, 101) == 1


def test_concurrent_users(queue):
    users = list(range(1, 101))

    with ThreadPoolExecutor(max_workers=10) as pool:
        positions = list(
            pool.map(
                lambda user: queue.join_queue(1, user),
                users,
            )
        )

    assert queue.get_queue_size(1) == 100
    assert sorted(positions) == list(range(1, 101))


def test_concurrent_duplicate_join(queue):
    with ThreadPoolExecutor(max_workers=10) as pool:
        positions = list(
            pool.map(
                lambda _: queue.join_queue(1, 101),
                range(20),
            )
        )

    assert queue.get_queue_size(1) == 1
    assert positions == [1] * 20
