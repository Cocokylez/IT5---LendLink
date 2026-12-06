from datetime import date, datetime, timedelta, timezone


PH_TIME = timezone(timedelta(hours=8))


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def ph_now() -> datetime:
    """Return the current Philippine timestamp."""
    return datetime.now(PH_TIME)


def ph_today() -> date:
    """Return the current Philippine calendar date."""
    return ph_now().date()


def to_ph_time(value: datetime | None) -> datetime | None:
    """Convert a stored UTC timestamp to Philippine time."""

    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(PH_TIME)