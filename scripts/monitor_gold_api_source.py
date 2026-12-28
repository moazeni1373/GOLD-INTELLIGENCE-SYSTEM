from __future__ import annotations

import json
import math
import time
import urllib.request
from datetime import datetime, timezone

from sqlalchemy import text

from gis.db import engine


API_URL = "https://api.gold-api.com/price/XAU"
PROVIDER_NAME = "Gold-API"
DATASET_NAME = "XAU Spot Price"
ALERT_TYPE = "SOURCE_HEALTH"
ALERT_ENTITY_TYPE = "SOURCE"

UNAVAILABLE_AFTER_FAILURES = 3
MAX_FUTURE_TIMESTAMP_SECONDS = 300


def load_source_configuration():
    with engine.connect() as connection:
        row = connection.execute(
            text("""
                SELECT
                    s.source_id,
                    p.request_timeout_seconds,
                    p.policy_version,
                    p.freshness_warning_seconds,
                    p.stale_threshold_seconds,
                    p.polling_interval_seconds
                FROM evidence.sources s
                JOIN evidence.source_availability_policies p
                  ON p.source_id = s.source_id
                WHERE s.provider_name = :provider
                  AND s.dataset_name = :dataset
                  AND s.is_active = TRUE
                  AND p.policy_status = 'APPROVED'
                  AND p.schedule_mode = 'ALWAYS'
                  AND p.effective_from <= NOW()
                  AND (
                      p.effective_until IS NULL
                      OR p.effective_until > NOW()
                  )
                ORDER BY p.policy_version DESC
                LIMIT 1
            """),
            {
                "provider": PROVIDER_NAME,
                "dataset": DATASET_NAME,
            },
        ).mappings().one_or_none()

    if row is None:
        raise RuntimeError(
            "No active source or approved ALWAYS availability policy found."
        )

    warning = row["freshness_warning_seconds"]
    stale = row["stale_threshold_seconds"]

    if (
        warning is None
        or stale is None
        or warning <= 0
        or stale <= warning
    ):
        raise RuntimeError("Invalid source freshness policy thresholds.")

    return row


def check_provider(
    timeout_seconds: int,
    freshness_warning_seconds: int,
    stale_threshold_seconds: int,
) -> dict:
    request = urllib.request.Request(
        API_URL,
        headers={"Accept": "application/json"},
    )

    started = time.perf_counter()
    checked_at = datetime.now(timezone.utc)

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout_seconds,
        ) as response:
            status_code = response.status
            payload = json.loads(response.read().decode("utf-8"))

        response_time_ms = int(
            (time.perf_counter() - started) * 1000
        )

        if status_code != 200:
            raise RuntimeError(
                f"Unexpected HTTP status: {status_code}"
            )

        if not isinstance(payload, dict):
            raise ValueError("Provider response must be a JSON object.")

        price = float(payload.get("price", 0))

        if (
            payload.get("symbol") != "XAU"
            or payload.get("currency") != "USD"
            or not math.isfinite(price)
            or price <= 0
            or not payload.get("updatedAt")
        ):
            raise ValueError("Invalid Gold-API response payload.")

        provider_timestamp = datetime.fromisoformat(
            payload["updatedAt"].replace("Z", "+00:00")
        )

        if (
            provider_timestamp.tzinfo is None
            or provider_timestamp.utcoffset() is None
        ):
            raise ValueError(
                "Provider timestamp must include a timezone."
            )

        age_seconds = (
            checked_at - provider_timestamp.astimezone(timezone.utc)
        ).total_seconds()

        if age_seconds < -MAX_FUTURE_TIMESTAMP_SECONDS:
            raise ValueError(
                "Provider timestamp is more than 5 minutes in the future."
            )

        age_seconds = max(0, age_seconds)

        if age_seconds <= freshness_warning_seconds:
            freshness_status = "FRESH"
            health_status = "HEALTHY"
            freshness_error = None

        elif age_seconds <= stale_threshold_seconds:
            freshness_status = "WARNING"
            health_status = "DEGRADED"
            freshness_error = (
                f"Provider data is delayed: {age_seconds:.0f} seconds old."
            )

        else:
            freshness_status = "STALE"
            health_status = "UNAVAILABLE"
            freshness_error = (
                f"Provider data is stale: {age_seconds:.0f} seconds old."
            )

        return {
            "success": True,
            "health_status": health_status,
            "freshness_status": freshness_status,
            "age_seconds": round(age_seconds, 2),
            "response_time_ms": response_time_ms,
            "http_status": status_code,
            "provider_timestamp": provider_timestamp.isoformat(),
            "freshness_warning_seconds": freshness_warning_seconds,
            "stale_threshold_seconds": stale_threshold_seconds,
            "error": freshness_error,
        }

    except Exception as exc:
        response_time_ms = int(
            (time.perf_counter() - started) * 1000
        )

        return {
            "success": False,
            "health_status": None,
            "freshness_status": "UNKNOWN",
            "age_seconds": None,
            "response_time_ms": response_time_ms,
            "http_status": None,
            "provider_timestamp": None,
            "freshness_warning_seconds": freshness_warning_seconds,
            "stale_threshold_seconds": stale_threshold_seconds,
            "error": f"{type(exc).__name__}: {exc}",
        }


def persist_health(source_id, check: dict) -> dict:
    now = datetime.now(timezone.utc)

    with engine.begin() as connection:
        connection.execute(
            text("""
                SELECT pg_advisory_xact_lock(
                    hashtext('GIS_SOURCE_HEALTH_GOLD_API')
                )
            """)
        )

        previous = connection.execute(
            text("""
                SELECT
                    consecutive_failures,
                    last_success_at
                FROM system.source_health
                WHERE source_id = :source_id
                ORDER BY checked_at DESC
                LIMIT 1
            """),
            {"source_id": source_id},
        ).mappings().one_or_none()

        previous_failures = (
            previous["consecutive_failures"] if previous else 0
        )
        previous_success = (
            previous["last_success_at"] if previous else None
        )

        if check["success"]:
            health_status = check["health_status"]

            if health_status == "HEALTHY":
                consecutive_failures = 0
                last_success_at = now

            else:
                # A reachable provider with stale data is not a
                # successful fresh-data check.
                consecutive_failures = 0
                last_success_at = previous_success

        else:
            consecutive_failures = previous_failures + 1
            last_success_at = previous_success

            if consecutive_failures >= UNAVAILABLE_AFTER_FAILURES:
                health_status = "UNAVAILABLE"
            else:
                health_status = "DEGRADED"

        severity = (
            "ERROR" if health_status == "UNAVAILABLE"
            else "WARNING" if health_status == "DEGRADED"
            else None
        )

        details = {
            "monitor": "gold_api_source_monitor",
            "checked_at": now.isoformat(),
            "http_status": check["http_status"],
            "provider_timestamp": check["provider_timestamp"],
            "response_time_ms": check["response_time_ms"],
            "freshness_status": check["freshness_status"],
            "age_seconds": check["age_seconds"],
            "freshness_warning_seconds":
                check["freshness_warning_seconds"],
            "stale_threshold_seconds":
                check["stale_threshold_seconds"],
            "error": check["error"],
        }

        connection.execute(
            text("""
                INSERT INTO system.source_health (
                    health_id,
                    source_id,
                    health_status,
                    checked_at,
                    response_time_ms,
                    consecutive_failures,
                    last_success_at,
                    last_error,
                    details
                )
                VALUES (
                    gen_random_uuid(),
                    :source_id,
                    :health_status,
                    :checked_at,
                    :response_time_ms,
                    :consecutive_failures,
                    :last_success_at,
                    :last_error,
                    CAST(:details AS jsonb)
                )
            """),
            {
                "source_id": source_id,
                "health_status": health_status,
                "checked_at": now,
                "response_time_ms": check["response_time_ms"],
                "consecutive_failures": consecutive_failures,
                "last_success_at": last_success_at,
                "last_error": check["error"],
                "details": json.dumps(details),
            },
        )

        active_alert = connection.execute(
            text("""
                SELECT alert_id
                FROM system.system_alerts
                WHERE alert_type = :alert_type
                  AND entity_type = :entity_type
                  AND entity_id = :entity_id
                  AND alert_status IN ('OPEN', 'ACKNOWLEDGED')
                ORDER BY triggered_at DESC
                LIMIT 1
                FOR UPDATE
            """),
            {
                "alert_type": ALERT_TYPE,
                "entity_type": ALERT_ENTITY_TYPE,
                "entity_id": str(source_id),
            },
        ).mappings().one_or_none()

        if health_status == "HEALTHY":
            if active_alert:
                connection.execute(
                    text("""
                        UPDATE system.system_alerts
                        SET
                            alert_status = 'RESOLVED',
                            resolved_at = :resolved_at,
                            resolution_notes = :notes,
                            metadata = CAST(:metadata AS jsonb)
                        WHERE alert_id = :alert_id
                    """),
                    {
                        "alert_id": active_alert["alert_id"],
                        "resolved_at": now,
                        "notes": (
                            "Provider is reachable and data freshness "
                            "is within the approved warning threshold."
                        ),
                        "metadata": json.dumps(details),
                    },
                )

        else:
            description = (
                f"{PROVIDER_NAME} health status: {health_status}. "
                f"Freshness: {check['freshness_status']}. "
                f"Data age: {check['age_seconds']} seconds. "
                f"Consecutive connection failures: "
                f"{consecutive_failures}. "
                f"Latest issue: {check['error']}"
            )

            if active_alert:
                connection.execute(
                    text("""
                        UPDATE system.system_alerts
                        SET
                            severity = :severity,
                            description = :description,
                            metadata = CAST(:metadata AS jsonb)
                        WHERE alert_id = :alert_id
                    """),
                    {
                        "alert_id": active_alert["alert_id"],
                        "severity": severity,
                        "description": description,
                        "metadata": json.dumps(details),
                    },
                )
            else:
                connection.execute(
                    text("""
                        INSERT INTO system.system_alerts (
                            alert_id,
                            alert_type,
                            severity,
                            alert_status,
                            title,
                            description,
                            entity_type,
                            entity_id,
                            triggered_at,
                            metadata
                        )
                        VALUES (
                            gen_random_uuid(),
                            :alert_type,
                            :severity,
                            'OPEN',
                            :title,
                            :description,
                            :entity_type,
                            :entity_id,
                            :triggered_at,
                            CAST(:metadata AS jsonb)
                        )
                    """),
                    {
                        "alert_type": ALERT_TYPE,
                        "severity": severity,
                        "title": f"{PROVIDER_NAME} source health issue",
                        "description": description,
                        "entity_type": ALERT_ENTITY_TYPE,
                        "entity_id": str(source_id),
                        "triggered_at": now,
                        "metadata": json.dumps(details),
                    },
                )

    return {
        "health_status": health_status,
        "freshness_status": check["freshness_status"],
        "age_seconds": check["age_seconds"],
        "consecutive_failures": consecutive_failures,
        "response_time_ms": check["response_time_ms"],
        "last_error": check["error"],
    }


def run_monitor() -> dict:
    config = load_source_configuration()

    check = check_provider(
        timeout_seconds=config["request_timeout_seconds"],
        freshness_warning_seconds=config["freshness_warning_seconds"],
        stale_threshold_seconds=config["stale_threshold_seconds"],
    )

    health = persist_health(
        source_id=config["source_id"],
        check=check,
    )

    return {
        "provider": PROVIDER_NAME,
        "dataset": DATASET_NAME,
        "source_id": str(config["source_id"]),
        "policy_version": config["policy_version"],
        "polling_interval_seconds": config["polling_interval_seconds"],
        **health,
    }


if __name__ == "__main__":
    try:
        print(
            json.dumps(
                run_monitor(),
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )
    except Exception as exc:
        print(
            json.dumps({
                "status": "FAILED",
                "error_type": type(exc).__name__,
                "error": str(exc),
            }, indent=2, ensure_ascii=False)
        )
        raise
