
import pytest
from pydantic import ValidationError

from schemas import DropCreate


def valid_drop_data():
    return {
        "title": "Winter Rave",
        "city": "Almaty",
        "starts_at": "2026-12-10T10:00:00+05:00",
        "ends_at": "2026-12-10T14:00:00+05:00",
        "max_per_user": 4,
        "tiers": [
            {
                "name": "GA",
                "price_cents": 15000,
                "total_qty": 100,
            },
            {
                "name": "VIP",
                "price_cents": 40000,
                "total_qty": 20,
            },
        ],
    }


def test_valid_drop():
    drop = DropCreate(**valid_drop_data())

    assert drop.title == "Winter Rave"
    assert drop.city == "Almaty"
    assert len(drop.tiers) == 2
    assert drop.tiers[0].price_cents == 15000
    assert drop.tiers[1].total_qty == 20


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", ""),
        ("city", ""),
        ("max_per_user", 0),
        ("max_per_user", -1),
        ("max_per_user", 121),
        ("tiers", []),
    ],
)
def test_invalid_drop_fields(field, value):
    data = valid_drop_data()
    data[field] = value

    with pytest.raises(ValidationError):
        DropCreate(**data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", ""),
        ("price_cents", -1),
        ("total_qty", 0),
        ("total_qty", -1),
        ("price_cents", 100_000_001),
        ("total_qty", 2147483648),
    ],
)
def test_invalid_tier_fields(field, value):
    data = valid_drop_data()
    data["tiers"][0][field] = value

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_invalid_sale_period():
    data = valid_drop_data()
    data["starts_at"] = data["ends_at"]

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_reversed_sale_period():
    data = valid_drop_data()
    data["starts_at"] = "2026-12-11T10:00:00+05:00"

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_datetime_without_timezone():
    data = valid_drop_data()
    data["starts_at"] = "2026-12-10T10:00:00"

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_duplicate_tier_names():
    data = valid_drop_data()
    data["tiers"][1]["name"] = "GA"

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_unknown_field():
    data = valid_drop_data()
    data["unknown_field"] = True

    with pytest.raises(ValidationError):
        DropCreate(**data)


def test_free_ticket():
    data = valid_drop_data()
    data["tiers"][0]["price_cents"] = 0

    drop = DropCreate(**data)

    assert drop.tiers[0].price_cents == 0


def test_exact_ticket_limit():
    data = valid_drop_data()
    data["max_per_user"] = 120

    drop = DropCreate(**data)

    assert drop.max_per_user == 120
def test_maximum_ticket_price():
    data = valid_drop_data()
    data["tiers"][0]["price_cents"] = 100_000_000

    drop = DropCreate(**data)

    assert drop.tiers[0].price_cents == 100_000_000