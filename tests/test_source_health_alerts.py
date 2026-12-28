import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PROJECT_ROOT / "scripts" / "monitor_gold_api_source.py"

spec = importlib.util.spec_from_file_location(
    "gold_api_source_monitor",
    MODULE_PATH,
)
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


SOURCE_ID = "34620ceb-a534-4724-93c8-4a720c00c013"


def make_result(row):
    result = MagicMock()
    result.mappings.return_value.one_or_none.return_value = row
    return result


class SourceHealthAlertTests(unittest.TestCase):

    def execute_persist(self, check, previous, active_alert):
        connection = MagicMock()
        connection.execute.side_effect = [
            MagicMock(),                 # Advisory lock
            make_result(previous),       # Previous health
            MagicMock(),                 # Health insert
            make_result(active_alert),   # Active alert lookup
            MagicMock(),                 # Alert operation
        ]

        context = MagicMock()
        context.__enter__.return_value = connection
        context.__exit__.return_value = False

        with patch.object(monitor.engine, "begin", return_value=context):
            result = monitor.persist_health(SOURCE_ID, check)

        statements = [
            str(call.args[0])
            for call in connection.execute.call_args_list
            if call.args
        ]

        parameters = [
            call.args[1]
            for call in connection.execute.call_args_list
            if len(call.args) > 1
        ]

        return result, statements, parameters

    def make_check(self, health_status, freshness_status):
        return {
            "success": freshness_status != "UNKNOWN",
            "health_status": health_status,
            "freshness_status": freshness_status,
            "age_seconds": 4000 if freshness_status == "STALE" else 1200,
            "response_time_ms": 150,
            "http_status": 200,
            "provider_timestamp": datetime.now(
                timezone.utc
            ).isoformat(),
            "freshness_warning_seconds": 900,
            "stale_threshold_seconds": 3600,
            "error": "Simulated health issue",
        }

    def test_creates_alert_when_source_degrades(self):
        check = self.make_check("DEGRADED", "WARNING")

        result, statements, parameters = self.execute_persist(
            check,
            previous=None,
            active_alert=None,
        )

        self.assertEqual(result["health_status"], "DEGRADED")
        self.assertTrue(
            any("INSERT INTO system.system_alerts" in sql
                for sql in statements)
        )
        self.assertTrue(
            any(
                isinstance(params, dict)
                and params.get("severity") == "WARNING"
                for params in parameters
            )
        )

    def test_escalates_existing_alert_to_error(self):
        check = self.make_check("UNAVAILABLE", "STALE")

        result, statements, parameters = self.execute_persist(
            check,
            previous={
                "consecutive_failures": 2,
                "last_success_at": None,
            },
            active_alert={"alert_id": "test-alert-id"},
        )

        self.assertEqual(result["health_status"], "UNAVAILABLE")
        self.assertEqual(result["consecutive_failures"], 0)
        self.assertTrue(
            any("UPDATE system.system_alerts" in sql
                for sql in statements)
        )
        self.assertTrue(
            any(
                isinstance(params, dict)
                and params.get("severity") == "ERROR"
                for params in parameters
            )
        )

    def test_resolves_alert_after_recovery(self):
        check = self.make_check("HEALTHY", "FRESH")

        result, statements, parameters = self.execute_persist(
            check,
            previous={
                "consecutive_failures": 0,
                "last_success_at": datetime.now(timezone.utc),
            },
            active_alert={"alert_id": "test-alert-id"},
        )

        self.assertEqual(result["health_status"], "HEALTHY")
        self.assertTrue(
            any(
                "alert_status = 'RESOLVED'" in sql
                for sql in statements
            )
        )
        self.assertTrue(
            any(
                isinstance(params, dict)
                and params.get("notes")
                and "freshness" in params["notes"].lower()
                for params in parameters
            )
        )


if __name__ == "__main__":
    unittest.main()

