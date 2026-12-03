
from decimal import Decimal

import pytest
from pydantic import ValidationError

from schemas import DropCreate


def valid_drop_data():
    return {
        "title": "Music Festival",
        "city": "Almaty",
        "event_at": "2026-12-20T18:00:00+05:00",
        "start_at": "2026-12-10T10:00:00+05:00",
        "end_at": "2026-12-19T20:00:00+05:00",
        "total_tickets": 1000,
        "max_per_user": 4,
        "price": "15000.00",
    }


def test_valid_drop():
    drop = DropCreate(**valid_drop_data())

    assert drop.title == "Music Festival"
    assert drop.city == "Almaty"
    assert drop.total_tickets == 1000
    assert drop.price == Decimal("15000.00")


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", ""),
        ("city", ""),
        ("total_tickets", 0),
        ("total_tickets", -1),
        ("max_per_user", 0),
        ("max_per_user", 1001),
        ("price", -100),
        ("price", 0),
    ],
)
def test_invalid_drop_fields(field, value):
    data = valid_drop_data()
    data[field] = value

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_invalid_sale_period():
    data = valid_drop_data()
    data["start_at"] = data["end_at"]

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_sale_ends_after_event():
    data = valid_drop_data()
    data["end_at"] = "2026-12-25T10:00:00+05:00"

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_datetime_without_timezone():
    data = valid_drop_data()
    data["start_at"] = "2026-12-10T10:00:00"

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_unknown_field():
    data = valid_drop_data()
    data["unknown_field"] = True

    with pytest.raises(ValidationError):
        DropCreate(**data)
