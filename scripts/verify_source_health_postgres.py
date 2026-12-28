from __future__ import annotations

import json
from contextlib import contextmanager
from unittest.mock import patch

from sqlalchemy import text

from gis.db import engine
from monitor_gold_api_source import persist_health


SOURCE_ID = "34620ceb-a534-4724-93c8-4a720c00c013"


def make_check(health_status, freshness_status, age_seconds):
    return {
        "success": True,
        "health_status": health_status,
        "freshness_status": freshness_status,
        "age_seconds": age_seconds,
        "response_time_ms": 100,
        "http_status": 200,
        "provider_timestamp": "2026-12-25T10:00:00+00:00",
        "freshness_warning_seconds": 900,
        "stale_threshold_seconds": 3600,
        "error": (
            None if health_status == "HEALTHY"
            else f"Integration test: {freshness_status}"
        ),
    }


def get_counts(connection):
    health_count = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM system.source_health
            WHERE source_id = :source_id
        """),
        {"source_id": SOURCE_ID},
    ).scalar_one()

    alert_count = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM system.system_alerts
            WHERE alert_type = 'SOURCE_HEALTH'
              AND entity_type = 'SOURCE'
              AND entity_id = :entity_id
        """),
        {"entity_id": SOURCE_ID},
    ).scalar_one()

    return health_count, alert_count


def verify_alert(connection, expected_severity, expected_status):
    row = connection.execute(
        text("""
            SELECT severity, alert_status
            FROM system.system_alerts
            WHERE alert_type = 'SOURCE_HEALTH'
              AND entity_type = 'SOURCE'
              AND entity_id = :entity_id
              AND alert_status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')
            ORDER BY triggered_at DESC
            LIMIT 1
        """),
        {"entity_id": SOURCE_ID},
    ).mappings().one_or_none()

    if row is None:
        raise AssertionError("Expected alert was not found.")

    if row["severity"] != expected_severity:
        raise AssertionError(
            f"Expected severity {expected_severity}, got {row['severity']}"
        )

    if row["alert_status"] != expected_status:
        raise AssertionError(
            f"Expected status {expected_status}, got {row['alert_status']}"
        )


def main():
    # Read baseline counts using an independent connection.
    with engine.connect() as baseline_connection:
        before_counts = get_counts(baseline_connection)

    # Start a clean transaction on a separate connection.
    with engine.connect() as connection:
        transaction = connection.begin()

        @contextmanager
        def shared_transaction():
            yield connection

        try:
            with patch.object(
                engine,
                "begin",
                side_effect=shared_transaction,
            ):
                # Step 1: Create a WARNING alert.
                result = persist_health(
                    SOURCE_ID,
                    make_check("DEGRADED", "WARNING", 1200),
                )

                assert result["health_status"] == "DEGRADED"
                verify_alert(connection, "WARNING", "OPEN")
                print("PASS: WARNING alert created in PostgreSQL.")

                # Step 2: Escalate the existing alert to ERROR.
                result = persist_health(
                    SOURCE_ID,
                    make_check("UNAVAILABLE", "STALE", 4000),
                )

                assert result["health_status"] == "UNAVAILABLE"
                verify_alert(connection, "ERROR", "OPEN")
                print("PASS: Existing alert escalated to ERROR.")

                # Step 3: Recover and resolve the alert.
                result = persist_health(
                    SOURCE_ID,
                    make_check("HEALTHY", "FRESH", 30),
                )

                assert result["health_status"] == "HEALTHY"
                verify_alert(connection, "ERROR", "RESOLVED")
                print("PASS: Alert resolved after recovery.")

                # Verify temporary records before rollback.
                current_counts = get_counts(connection)

                assert current_counts[0] == before_counts[0] + 3, (
                    "Expected three temporary health records."
                )

                assert current_counts[1] == before_counts[1] + 1, (
                    "Expected one temporary alert."
                )

                print("PASS: Temporary database records verified.")

        finally:
            if transaction.is_active:
                transaction.rollback()

    # Verify rollback using a new database connection.
    with engine.connect() as verification_connection:
        after_counts = get_counts(verification_connection)

    if after_counts != before_counts:
        raise AssertionError(
            "Rollback verification failed: database counts changed."
        )

    print("PASS: ROLLBACK verified. No test records remain.")

    print(json.dumps({
        "result": "SUCCESS",
        "health_records_before": before_counts[0],
        "health_records_after": after_counts[0],
        "alerts_before": before_counts[1],
        "alerts_after": after_counts[1],
        "rollback_verified": True,
    }, indent=2))


if __name__ == "__main__":
    main()
