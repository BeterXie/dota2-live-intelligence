from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any


class RepositoryDataError(ValueError):
    """A stable legacy column could not be mapped to its domain contract."""


def utc_datetime(value: Any, *, column: str) -> datetime:
    if isinstance(value, str):
        candidate = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError as error:
            raise RepositoryDataError(f"{column} is not a valid timestamp") from error
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise RepositoryDataError(f"{column} is not a timestamp")
    if parsed.utcoffset() is None:
        raise RepositoryDataError(f"{column} must include a timezone")
    return parsed.astimezone(UTC)


def optional_utc_datetime(value: Any, *, column: str) -> datetime | None:
    return None if value is None else utc_datetime(value, column=column)


def decimal_price(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise RepositoryDataError("price is not numeric")
    return float(value)
