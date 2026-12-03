"""Unit tests for the cancellation rule (no database needed)."""
from datetime import datetime, timedelta, timezone

import pytest

from orders_service import refund_policy

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def test_pending_order_is_released():
    assert refund_policy("pending", NOW + timedelta(hours=1), NOW) == "release"


def test_paid_order_refunded_more_than_24h_before_start():
    assert refund_policy("paid", NOW + timedelta(days=2), NOW) == "refund"


def test_paid_order_refunded_exactly_24h_before_start():
    assert refund_policy("paid", NOW + timedelta(hours=24), NOW) == "refund"


def test_paid_order_too_late_less_than_24h_before_start():
    assert refund_policy("paid", NOW + timedelta(hours=23), NOW) == "too_late"


@pytest.mark.parametrize("status", ["cancelled", "refunded"])
def test_cancel_twice_is_a_no_op(status):
    assert refund_policy(status, NOW, NOW) == "already_done"


def test_unknown_status_raises():
    with pytest.raises(ValueError):
        refund_policy("weird", NOW, NOW)