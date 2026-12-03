
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest

import drops_repo
from drop_service import DropStatus
from schemas import DropCreate


@pytest.fixture
def mock_db(monkeypatch):
    conn = MagicMock()
    cursor = MagicMock()

    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor

    monkeypatch.setattr(
        drops_repo,
        "get_conn",
        lambda: conn,
    )

    return conn, cursor


@pytest.fixture
def drop_data():
    return DropCreate(
        title="Winter Rave",
        city="Almaty",
        starts_at=datetime(
            2099, 12, 10, 10, 0,
            tzinfo=timezone.utc,
        ),
        ends_at=datetime(
            2099, 12, 10, 14, 0,
            tzinfo=timezone.utc,
        ),
        max_per_user=4,
        tiers=[
            {
                "name": "General Admission",
                "price_cents": 15000,
                "total_qty": 100,
            },
            {
                "name": "VIP",
                "price_cents": 40000,
                "total_qty": 20,
            },
        ],
    )


def test_create_drop(mock_db, drop_data):
    conn, cursor = mock_db

    cursor.fetchone.side_effect = [
        {"id": 1, "title": "Winter Rave"},
        {"id": 1, "drop_id": 1, "name": "General Admission"},
        {"id": 2, "drop_id": 1, "name": "VIP"},
    ]

    result = drops_repo.create_drop(
        drop_data,
        created_by=1,
    )

    assert result["id"] == 1
    assert result["title"] == "Winter Rave"
    assert len(result["tiers"]) == 2
    assert cursor.execute.call_count == 3

    first_params = cursor.execute.call_args_list[0].args[1]

    assert first_params[4] == "scheduled"
    assert first_params[6] == 1

    tier_params = cursor.execute.call_args_list[1].args[1]

    assert tier_params == (
        1, "General Admission", 15000, 100, 100
    )

    conn.__exit__.assert_called_once_with(
        None, None, None
    )


def test_create_drop_propagates_database_error(
    mock_db,
    drop_data,
):
    conn, cursor = mock_db

    cursor.fetchone.return_value = {"id": 1}

    cursor.execute.side_effect = [
        None,
        RuntimeError("Database error"),
    ]

    with pytest.raises(
        RuntimeError,
        match="Database error",
    ):
        drops_repo.create_drop(
            drop_data,
            created_by=1,
        )

    assert conn.__exit__.call_args.args[0] is RuntimeError


def test_get_drop_by_id(mock_db):
    _, cursor = mock_db

    cursor.fetchone.return_value = {
        "id": 1,
        "title": "Winter Rave",
    }

    cursor.fetchall.return_value = [
        {"id": 1, "drop_id": 1, "name": "VIP"}
    ]

    result = drops_repo.get_drop_by_id(1)

    assert result["id"] == 1
    assert len(result["tiers"]) == 1
    assert cursor.execute.call_count == 2


def test_get_nonexistent_drop(mock_db):
    _, cursor = mock_db

    cursor.fetchone.return_value = None

    result = drops_repo.get_drop_by_id(999)

    assert result is None
    assert cursor.execute.call_count == 1


def test_list_drops_without_filters(mock_db):
    _, cursor = mock_db

    cursor.fetchall.side_effect = [
        [
            {"id": 1, "title": "Winter Rave"},
            {"id": 2, "title": "Jazz Night"},
        ],
        [
            {"id": 1, "drop_id": 1, "name": "VIP"},
            {"id": 2, "drop_id": 2, "name": "Standard"},
        ],
    ]

    result = drops_repo.list_drops()

    assert len(result) == 2
    assert result[0]["tiers"][0]["name"] == "VIP"
    assert result[1]["tiers"][0]["name"] == "Standard"

    assert cursor.execute.call_count == 2


def test_list_drops_empty(mock_db):
    _, cursor = mock_db

    cursor.fetchall.return_value = []

    assert drops_repo.list_drops() == []
    assert cursor.execute.call_count == 1


def test_filter_by_city(mock_db):
    _, cursor = mock_db

    cursor.fetchall.return_value = []

    drops_repo.list_drops(city="Almaty")

    query, params = cursor.execute.call_args.args

    assert "LOWER(city) = LOWER(%s)" in query
    assert params == ["Almaty"]


def test_filter_by_status(mock_db):
    _, cursor = mock_db

    cursor.fetchall.return_value = []

    drops_repo.list_drops(status=DropStatus.OPEN)

    query, params = cursor.execute.call_args.args

    assert "status = %s" in query
    assert params == ["open"]


def test_filter_by_date(mock_db):
    _, cursor = mock_db

    cursor.fetchall.return_value = []

    selected_date = date(2026, 12, 10)

    drops_repo.list_drops(
        drop_date=selected_date,
    )

    query, params = cursor.execute.call_args.args

    assert "AT TIME ZONE 'UTC'" in query
    assert params == [selected_date]


def test_combined_filters(mock_db):
    _, cursor = mock_db

    cursor.fetchall.return_value = []

    selected_date = date(2026, 12, 10)

    drops_repo.list_drops(
        city="Almaty",
        status=DropStatus.OPEN,
        drop_date=selected_date,
    )

    query, params = cursor.execute.call_args.args

    assert "LOWER(city) = LOWER(%s)" in query
    assert "status = %s" in query
    assert "AT TIME ZONE 'UTC'" in query
    assert query.count(" AND ") == 2

    assert params == [
        "Almaty",
        "open",
        selected_date,
    ]


def test_city_filter_uses_parameterized_sql(mock_db):
    _, cursor = mock_db

    cursor.fetchall.return_value = []

    city = "Almaty' OR '1'='1"

    drops_repo.list_drops(city=city)

    query, params = cursor.execute.call_args.args

    assert city not in query
    assert params == [city]
