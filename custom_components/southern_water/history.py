"""Parse Southern Water usage history."""

from datetime import datetime
from math import isfinite


def _number(value):
    number = float(value)
    if not isfinite(number) or number < 0:
        raise ValueError("Invalid usage value")
    return number


def parse_history(payload):
    """Return the most recent usage period, or None for empty history."""
    try:
        items = payload["result"]["items"]
        if not isinstance(items, list):
            raise ValueError("Invalid usage history")
        if not items:
            return None

        def period_end(item):
            return datetime.fromisoformat(item["lastReadDate"]).date()

        item = max(items, key=period_end)
        start = datetime.fromisoformat(item["startReadDate"]).date()
        end = period_end(item)
        days = int(item["noOfDays"])
        if days <= 0 or start > end:
            raise ValueError("Invalid usage period")
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": days,
            "consumption": _number(item["consumption"]),
            "daily_average": _number(item["dailyAverage"]),
            "cost_per_day": _number(item["costPerDay"]),
        }
    except (KeyError, TypeError, ValueError, OverflowError) as err:
        raise ValueError("Invalid Southern Water usage response") from err
