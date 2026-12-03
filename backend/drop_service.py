
from datetime import datetime, timezone
from enum import Enum


class DropStatus(str, Enum):
    SCHEDULED = "scheduled"
    OPEN = "open"
    CLOSED = "closed"


def get_drop_status(
    start_at: datetime,
    end_at: datetime,
    now: datetime | None = None,
) -> DropStatus:
    """Calculate the current status of a ticket drop."""

    if start_at.utcoffset() is None or end_at.utcoffset() is None:
        raise ValueError("Drop timestamps must be timezone-aware")

    if start_at >= end_at:
        raise ValueError("Start time must be before end time")

    if now is None:
        now = datetime.now(timezone.utc)

    if now.utcoffset() is None:
        raise ValueError("Current time must be timezone-aware")

    if now < start_at:
        return DropStatus.SCHEDULED

    if now >= end_at:
        return DropStatus.CLOSED

    return DropStatus.OPEN


def validate_ticket_limit(
    existing: int,
    requested: int,
    limit: int,
) -> None:
    """Validate the number of tickets requested by a user."""

    if existing < 0:
        raise ValueError("Existing ticket count cannot be negative")

    if requested <= 0:
        raise ValueError("Requested ticket count must be positive")

    if limit <= 0:
        raise ValueError("Ticket limit must be positive")

    if existing + requested > limit:
        raise ValueError("Ticket limit exceeded")


def validate_queue_join(status: DropStatus) -> None:
    """Allow users to join only an open ticket drop."""

    if status != DropStatus.OPEN:
        raise ValueError("Ticket drop is not open")
