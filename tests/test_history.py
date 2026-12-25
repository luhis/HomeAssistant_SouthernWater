"""Tests for parsing usage history without Home Assistant."""

import importlib.util
from pathlib import Path
import unittest

PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "southern_water"
    / "history.py"
)
spec = importlib.util.spec_from_file_location("southern_water_history", PATH)
history = importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)


def period(end, consumption="  7", days=25):
    return {
        "startReadDate": "2026-01-01T00:00:00",
        "lastReadDate": end,
        "noOfDays": days,
        "consumption": consumption,
        "dailyAverage": 280,
        "costPerDay": 2.36,
    }


class TestHistory(unittest.TestCase):
    def test_selects_latest_by_date_and_parses_padded_values(self):
        data = {"result": {"items": [
            period("2026-02-01T00:00:00", "  3.8"),
            period("2026-03-01T00:00:00"),
        ]}}
        self.assertEqual(history.parse_history(data), {
            "start": "2026-01-01", "end": "2026-03-01", "days": 25,
            "consumption": 7.0, "daily_average": 280.0, "cost_per_day": 2.36,
        })

    def test_empty_history(self):
        self.assertIsNone(history.parse_history({"result": {"items": []}}))

    def test_invalid_responses(self):
        for data in (
            {},
            {"result": {"items": {}}},
            {"result": {"items": [period("not-a-date")]}},
            {"result": {"items": [period("2026-02-01", "nan")]}},
            {"result": {"items": [period("2026-02-01", "-1")]}},
            {"result": {"items": [period("2026-02-01", days=0)]}},
            {"result": {"items": [period("2025-12-01")]}},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                history.parse_history(data)


if __name__ == "__main__":
    unittest.main()
