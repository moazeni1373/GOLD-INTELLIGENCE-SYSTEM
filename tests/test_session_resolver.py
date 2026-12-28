import unittest
from datetime import date, datetime, time, timezone

from gis.services.calendar.session_resolver import (
    resolve_from_calendar_data,
)


class SessionResolverTests(unittest.TestCase):

    def setUp(self):
        self.calendar = {
            "calendar_code": "COMEX_GC",
            "market_type": "FUTURES",
            "version_number": 1,
            "timezone_name": "America/Chicago",
            "sessions": [
                {
                    "weekday": day,
                    "session_name": "GLOBEX_OVERNIGHT",
                    "open_time": time(17, 0),
                    "close_time": time(16, 0),
                    "crosses_midnight": True,
                }
                for day in (7, 1, 2, 3, 4)
            ],
            "holidays": [],
            "exceptions": [],
        }

    def resolve(self, utc_time):
        return resolve_from_calendar_data(
            self.calendar,
            "COMEX_GC",
            datetime.fromisoformat(utc_time).replace(
                tzinfo=timezone.utc
            ),
        )

    def test_open_during_session(self):
        result = self.resolve("2026-12-22T16:00:00")
        self.assertEqual(result["status"], "OPEN")

    def test_daily_maintenance_break(self):
        result = self.resolve("2026-12-22T22:30:00")
        self.assertEqual(result["status"], "BREAK")

    def test_weekend_closed(self):
        result = self.resolve("2026-12-26T18:00:00")
        self.assertEqual(result["status"], "CLOSED")

    def test_full_day_holiday(self):
        self.calendar["holidays"] = [
            {
                "holiday_date": date(2026, 12, 22),
                "holiday_name": "Test Holiday",
                "closure_type": "FULL_DAY",
            }
        ]
        result = self.resolve("2026-12-22T16:00:00")
        self.assertEqual(result["status"], "HOLIDAY")

    def test_unapproved_calendar_is_unknown(self):
        result = resolve_from_calendar_data(
            None,
            "COMEX_GC",
            datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(result["status"], "UNKNOWN")

    def test_naive_datetime_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_from_calendar_data(
                self.calendar,
                "COMEX_GC",
                datetime(2026, 12, 22, 16, 0),
            )

    def test_dst_summer_time(self):
        result = self.resolve("2026-03-08T23:30:00")
        self.assertEqual(result["status"], "OPEN")
        self.assertTrue(result["local_time"].endswith("-05:00"))

    def test_dst_winter_time(self):
        result = self.resolve("2026-01-11T23:30:00")
        self.assertEqual(result["status"], "OPEN")
        self.assertTrue(result["local_time"].endswith("-06:00"))

    def test_late_open(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 22),
                "exception_type": "LATE_OPEN",
                "open_time": time(18, 0),
                "close_time": None,
                "crosses_midnight": False,
            }
        ]
        before_open = self.resolve("2026-12-22T23:30:00")
        after_open = self.resolve("2026-12-23T00:30:00")
        self.assertEqual(before_open["status"], "CLOSED")
        self.assertEqual(after_open["status"], "OPEN")

    def test_early_close_overnight_session(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 22),
                "exception_type": "EARLY_CLOSE",
                "open_time": None,
                "close_time": time(12, 0),
                "crosses_midnight": False,
            }
        ]
        before_close = self.resolve("2026-12-22T17:00:00")
        after_close = self.resolve("2026-12-22T19:00:00")
        self.assertEqual(before_close["status"], "OPEN")
        self.assertEqual(after_close["status"], "CLOSED")

    def test_incomplete_early_close_returns_unknown(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 22),
                "exception_type": "EARLY_CLOSE",
                "open_time": None,
                "close_time": None,
                "crosses_midnight": False,
            }
        ]
        result = self.resolve("2026-12-22T17:00:00")
        self.assertEqual(result["status"], "UNKNOWN")

    def test_late_open_on_end_date_does_not_shift_previous_session(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 23),
                "exception_type": "LATE_OPEN",
                "open_time": time(18, 0),
                "close_time": None,
                "crosses_midnight": False,
            }
        ]
        result = self.resolve("2026-12-23T00:30:00")
        self.assertEqual(result["status"], "OPEN")

    def test_custom_session_replaces_regular_session(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 22),
                "exception_type": "CUSTOM_SESSION",
                "open_time": time(19, 0),
                "close_time": time(21, 0),
                "crosses_midnight": False,
            }
        ]

        before_custom = self.resolve("2026-12-23T00:30:00")
        during_custom = self.resolve("2026-12-23T01:30:00")
        after_custom = self.resolve("2026-12-23T03:30:00")

        self.assertEqual(before_custom["status"], "CLOSED")
        self.assertEqual(during_custom["status"], "OPEN")
        self.assertEqual(after_custom["status"], "CLOSED")

    def test_custom_session_on_end_date_does_not_close_previous_session(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 23),
                "exception_type": "CUSTOM_SESSION",
                "open_time": time(19, 0),
                "close_time": time(21, 0),
                "crosses_midnight": False,
            }
        ]

        result = self.resolve("2026-12-23T00:30:00")
        self.assertEqual(result["status"], "OPEN")

    def test_invalid_exception_type_returns_unknown(self):
        self.calendar["exceptions"] = [
            {
                "exception_date": date(2026, 12, 22),
                "exception_type": "UNSUPPORTED_TYPE",
                "open_time": None,
                "close_time": None,
                "crosses_midnight": False,
            }
        ]

        result = self.resolve("2026-12-22T17:00:00")
        self.assertEqual(result["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
