
from datetime import date, datetime, timedelta, timezone

from app.services.datetime_utils import (
    utc_now,
    ph_now,
    ph_today,
    to_ph_time,
)


def test_utc_now_has_correct_timezone():
    assert utc_now().utcoffset() == timedelta(0)


def test_ph_now_has_correct_timezone():
    assert ph_now().utcoffset() == timedelta(hours=8)


def test_ph_today_uses_philippine_date(monkeypatch):
    monkeypatch.setattr(
        "app.services.datetime_utils.ph_now",
        lambda: datetime(
            2026, 12, 7, 0, 30,
            tzinfo=timezone(timedelta(hours=8)),
        ),
    )

    assert ph_today() == date(2026, 12, 7)


def test_utc_timestamp_converts_to_philippine_time():
    timestamp = datetime(
        2026, 12, 6, 16, 30,
        tzinfo=timezone.utc,
    )

    result = to_ph_time(timestamp)

    assert result.date() == date(2026, 12, 7)
    assert result.hour == 0
    assert result.minute == 30
    assert result.utcoffset() == timedelta(hours=8)


def test_naive_database_timestamp_is_treated_as_utc():
    timestamp = datetime(2026, 12, 6, 16, 30)

    result = to_ph_time(timestamp)

    assert result.date() == date(2026, 12, 7)
    assert result.hour == 0
    assert result.minute == 30
    assert result.utcoffset() == timedelta(hours=8)


def test_missing_timestamp_returns_none():
    assert to_ph_time(None) is None


def test_philippine_timestamp_is_not_converted_twice():
    timestamp = datetime(
        2026, 12, 7, 8, 30,
        tzinfo=timezone(timedelta(hours=8)),
    )

    result = to_ph_time(timestamp)

    assert result == timestamp
    assert result.hour == 8
    assert result.utcoffset() == timedelta(hours=8)
