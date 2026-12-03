

import os

from redis import Redis
from redis_client import get_redis

JOIN_QUEUE_SCRIPT = """
local queue_key = KEYS[1]
local sequence_key = KEYS[2]
local user_id = ARGV[1]

local existing_rank = redis.call(
    'ZRANK', queue_key, user_id
)

if existing_rank then
    return existing_rank + 1
end

local sequence = redis.call(
    'INCR', sequence_key
)

redis.call(
    'ZADD', queue_key, sequence, user_id
)

return redis.call(
    'ZRANK', queue_key, user_id
) + 1
"""


class QueueService:
    """Redis-based FIFO ticket queue."""

    def __init__(self, redis_client: Redis):
        self.redis = redis_client
        self.join_script = self.redis.register_script(
            JOIN_QUEUE_SCRIPT
        )

    @staticmethod
    def queue_key(drop_id: int) -> str:
        return f"drop:{{{drop_id}}}:queue"

    @staticmethod
    def sequence_key(drop_id: int) -> str:
        return f"drop:{{{drop_id}}}:sequence"

    @staticmethod
    def validate_ids(
        drop_id: int,
        user_id: int,
    ) -> None:
        if drop_id <= 0:
            raise ValueError("Invalid drop ID")

        if user_id <= 0:
            raise ValueError("Invalid user ID")

    def join_queue(
        self,
        drop_id: int,
        user_id: int,
    ) -> int:
        """Join the queue and return a 1-based position."""

        self.validate_ids(drop_id, user_id)

        position = self.join_script(
            keys=[
                self.queue_key(drop_id),
                self.sequence_key(drop_id),
            ],
            args=[str(user_id)],
        )

        return int(position)

    def get_position(
        self,
        drop_id: int,
        user_id: int,
    ) -> int | None:
        """Return queue position or None."""

        self.validate_ids(drop_id, user_id)

        rank = self.redis.zrank(
            self.queue_key(drop_id),
            str(user_id),
        )

        if rank is None:
            return None

        return rank + 1

    def remove_user(
        self,
        drop_id: int,
        user_id: int,
    ) -> bool:
        """Remove a user from the queue."""

        self.validate_ids(drop_id, user_id)

        removed = self.redis.zrem(
            self.queue_key(drop_id),
            str(user_id),
        )

        return bool(removed)

    def get_queue_size(
        self,
        drop_id: int,
    ) -> int:
        """Return the number of queued users."""

        if drop_id <= 0:
            raise ValueError("Invalid drop ID")

        return self.redis.zcard(
            self.queue_key(drop_id)
        )

# ---------- Queue Admission ----------

ADMISSION_WINDOW = int(
    os.getenv("ADMISSION_WINDOW", "100000")
)


def _service() -> QueueService:
    return QueueService(get_redis())


def is_admitted(drop_id: int, user_id: int) -> bool:
    """Check whether the user is inside the admission window."""

    position = _service().get_position(drop_id, user_id)

    return (
        position is not None
        and position <= ADMISSION_WINDOW
    )


def leave_queue(drop_id: int, user_id: int) -> bool:
    """Remove the user after a successful hold."""

    return _service().remove_user(drop_id, user_id)
