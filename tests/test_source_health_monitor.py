import importlib.util
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PROJECT_ROOT / "scripts" / "monitor_gold_api_source.py"

spec = importlib.util.spec_from_file_location(
    "gold_api_source_monitor",
    MODULE_PATH,
)
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


class FakeResponse:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class SourceHealthMonitorTests(unittest.TestCase):

    def run_provider_check(self, timestamp):
        payload = {
            "symbol": "XAU",
            "currency": "USD",
            "price": 4500.25,
            "updatedAt": timestamp,
        }

        with patch.object(
            monitor.urllib.request,
            "urlopen",
            return_value=FakeResponse(payload),
        ):
            return monitor.check_provider(
                timeout_seconds=20,
                freshness_warning_seconds=900,
                stale_threshold_seconds=3600,
            )

    def test_fresh_data_is_healthy(self):
        timestamp = (
            datetime.now(timezone.utc) - timedelta(seconds=60)
        ).isoformat()

        result = self.run_provider_check(timestamp)

        self.assertTrue(result["success"])
        self.assertEqual(result["freshness_status"], "FRESH")
        self.assertEqual(result["health_status"], "HEALTHY")

    def test_warning_data_is_degraded(self):
        timestamp = (
            datetime.now(timezone.utc) - timedelta(seconds=1200)
        ).isoformat()

        result = self.run_provider_check(timestamp)

        self.assertTrue(result["success"])
        self.assertEqual(result["freshness_status"], "WARNING")
        self.assertEqual(result["health_status"], "DEGRADED")

    def test_stale_data_is_unavailable(self):
        timestamp = (
            datetime.now(timezone.utc) - timedelta(seconds=4000)
        ).isoformat()

        result = self.run_provider_check(timestamp)

        self.assertTrue(result["success"])
        self.assertEqual(result["freshness_status"], "STALE")
        self.assertEqual(result["health_status"], "UNAVAILABLE")

    def test_naive_timestamp_is_rejected(self):
        timestamp = (
            datetime.now(timezone.utc)
            .replace(tzinfo=None)
            .isoformat()
        )

        result = self.run_provider_check(timestamp)

        self.assertFalse(result["success"])
        self.assertEqual(result["freshness_status"], "UNKNOWN")

    def test_future_timestamp_is_rejected(self):
        timestamp = (
            datetime.now(timezone.utc) + timedelta(minutes=10)
        ).isoformat()

        result = self.run_provider_check(timestamp)

        self.assertFalse(result["success"])
        self.assertEqual(result["freshness_status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
