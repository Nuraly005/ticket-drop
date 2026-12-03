
from datetime import datetime, timedelta, timezone

import pytest

from drop_service import (
    DropStatus,
    get_drop_status,
    validate_ticket_limit,
    validate_queue_join,
)


START = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
END = START + timedelta(hours=2)


def test_scheduled_drop():
    now = START - timedelta(minutes=1)
    assert get_drop_status(START, END, now) == DropStatus.SCHEDULED


def test_open_drop():
    now = START + timedelta(minutes=30)
    assert get_drop_status(START, END, now) == DropStatus.OPEN


def test_closed_drop():
    now = END + timedelta(minutes=1)
    assert get_drop_status(START, END, now) == DropStatus.CLOSED


def test_drop_at_start_time():
    assert get_drop_status(START, END, START) == DropStatus.OPEN


def test_drop_at_end_time():
    assert get_drop_status(START, END, END) == DropStatus.CLOSED


def test_invalid_drop_dates():
    with pytest.raises(ValueError):
        get_drop_status(END, START, START)


def test_equal_drop_dates():
    with pytest.raises(ValueError):
        get_drop_status(START, START, START)


def test_naive_datetime():
    with pytest.raises(ValueError):
        get_drop_status(START.replace(tzinfo=None), END)


def test_valid_ticket_limit():
    validate_ticket_limit(1, 2, 4)


def test_exact_ticket_limit():
    validate_ticket_limit(2, 2, 4)


def test_exceeded_ticket_limit():
    with pytest.raises(ValueError, match="Ticket limit exceeded"):
        validate_ticket_limit(3, 2, 4)


@pytest.mark.parametrize("requested", [0, -1])
def test_invalid_ticket_quantity(requested):
    with pytest.raises(ValueError):
        validate_ticket_limit(0, requested, 4)


def test_negative_existing_tickets():
    with pytest.raises(ValueError):
        validate_ticket_limit(-1, 1, 4)


def test_invalid_limit():
    with pytest.raises(ValueError):
        validate_ticket_limit(0, 1, 0)


def test_join_open_queue():
    validate_queue_join(DropStatus.OPEN)


def test_join_scheduled_queue():
    with pytest.raises(ValueError):
        validate_queue_join(DropStatus.SCHEDULED)


def test_join_closed_queue():
    with pytest.raises(ValueError):
        validate_queue_join(DropStatus.CLOSED)
        
def test_drop_status_database_compatibility():
    assert {status.value for status in DropStatus} == {
        "scheduled",
        "open",
        "closed",
    }
