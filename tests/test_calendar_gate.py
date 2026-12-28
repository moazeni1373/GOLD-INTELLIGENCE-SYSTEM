import unittest
from datetime import datetime, timedelta, timezone

from gis.services.calendar.calendar_gate import evaluate_gate


class CalendarGateTests(unittest.TestCase):

    def setUp(self):
        self.now = datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc)

        self.policy = {
            "policy_version": 1,
            "schedule_mode": "MARKET_CALENDAR",
            "request_timeout_seconds": 20,
            "policy_status": "APPROVED",
            "effective_from": self.now - timedelta(days=1),
            "effective_until": None,
        }

        self.calendar = {
            "calendar_code": "TEST",
            "market_type": "FUTURES",
            "version_number": 1,
            "timezone_name": "America/Chicago",
            "sessions": [
                {
                    "weekday": 1,
                    "session_name": "TEST_SESSION",
                    "open_time": self._time(17, 0),
                    "close_time": self._time(16, 0),
                    "crosses_midnight": True,
                }
            ],
            "holidays": [],
            "exceptions": [],
        }

    @staticmethod
    def _time(hour, minute):
        from datetime import time
        return time(hour, minute)

    def test_draft_policy_blocks(self):
        self.policy["policy_status"] = "DRAFT"

        result = evaluate_gate(
            True, self.policy, self.calendar, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")
        self.assertEqual(result["reason"], "SOURCE_POLICY_NOT_APPROVED")

    def test_inactive_source_blocks(self):
        result = evaluate_gate(
            False, self.policy, self.calendar, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")

    def test_missing_policy_blocks(self):
        result = evaluate_gate(
            True, None, self.calendar, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")

    def test_missing_calendar_blocks(self):
        result = evaluate_gate(
            True, self.policy, None, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")
        self.assertEqual(result["market_status"], "UNKNOWN")

    def test_always_policy_allows_without_calendar(self):
        self.policy["schedule_mode"] = "ALWAYS"

        result = evaluate_gate(
            True, self.policy, None, "TEST", self.now
        )

        self.assertEqual(result["decision"], "ALLOW")
        self.assertEqual(result["request_timeout_seconds"], 20)

    def test_custom_policy_blocks_until_implemented(self):
        self.policy["schedule_mode"] = "CUSTOM"

        result = evaluate_gate(
            True, self.policy, None, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")
        self.assertEqual(
            result["reason"],
            "CUSTOM_SCHEDULE_NOT_IMPLEMENTED",
        )

    def test_expired_policy_blocks(self):
        self.policy["effective_until"] = self.now

        result = evaluate_gate(
            True, self.policy, self.calendar, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")
        self.assertEqual(result["reason"], "SOURCE_POLICY_EXPIRED")

    def test_future_policy_blocks(self):
        self.policy["effective_from"] = self.now + timedelta(hours=1)

        result = evaluate_gate(
            True, self.policy, self.calendar, "TEST", self.now
        )

        self.assertEqual(result["decision"], "BLOCKED")

    def test_market_closed_blocks(self):
        result = evaluate_gate(
            True, self.policy, self.calendar, "TEST",
            datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(result["decision"], "BLOCKED")
        self.assertEqual(result["market_status"], "CLOSED")

    def test_open_market_allows(self):
        result = evaluate_gate(
            True, self.policy, self.calendar, "TEST",
            datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(result["decision"], "ALLOW")
        self.assertEqual(result["market_status"], "OPEN")


if __name__ == "__main__":
    unittest.main()
