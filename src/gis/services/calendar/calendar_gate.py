from datetime import datetime, timezone

from sqlalchemy import text

from gis.db import engine
from gis.services.calendar.calendar_repository import load_calendar
from gis.services.calendar.session_resolver import resolve_from_calendar_data


def _blocked(reason: str, market_result: dict | None = None) -> dict:
    return {
        "decision": "BLOCKED",
        "provider_decision": "BLOCKED",
        "reason": reason,
        "market_status": (
            market_result.get("status") if market_result else "UNKNOWN"
        ),
        "market_reason": (
            market_result.get("reason") if market_result else "NOT_EVALUATED"
        ),
        "request_timeout_seconds": None,
        "policy_version": None,
    }


def evaluate_gate(
    source_active: bool,
    policy: dict | None,
    calendar: dict | None,
    calendar_code: str,
    at: datetime,
) -> dict:
    if at.tzinfo is None or at.utcoffset() is None:
        return _blocked("INVALID_REFERENCE_DATETIME")

    if not source_active:
        return _blocked("SOURCE_INACTIVE_OR_NOT_FOUND")

    if policy is None:
        return _blocked("NO_APPROVED_SOURCE_POLICY")

    if policy.get("policy_status") != "APPROVED":
        return _blocked("SOURCE_POLICY_NOT_APPROVED")

    effective_from = policy.get("effective_from")
    effective_until = policy.get("effective_until")

    if effective_from is None or effective_from > at:
        return _blocked("SOURCE_POLICY_NOT_YET_EFFECTIVE")

    if effective_until is not None and effective_until <= at:
        return _blocked("SOURCE_POLICY_EXPIRED")

    schedule_mode = policy.get("schedule_mode")

    # Market status is informational for ALWAYS policies.
    # It remains independent from Provider availability.
    market_result = resolve_from_calendar_data(
        calendar,
        calendar_code,
        at,
    )

    market_status = market_result.get("status", "UNKNOWN")
    market_reason = market_result.get("reason", "NO_MARKET_STATUS")

    if schedule_mode == "ALWAYS":
        return {
            "decision": "ALLOW",
            "provider_decision": "ALLOW",
            "reason": "APPROVED_ALWAYS_PROVIDER_POLICY",
            "market_status": market_status,
            "market_reason": market_reason,
            "request_timeout_seconds": policy["request_timeout_seconds"],
            "policy_version": policy.get("policy_version"),
        }

    if schedule_mode == "CUSTOM":
        return {
            **_blocked("CUSTOM_SCHEDULE_NOT_IMPLEMENTED", market_result),
            "policy_version": policy.get("policy_version"),
        }

    if schedule_mode != "MARKET_CALENDAR":
        return {
            **_blocked("UNSUPPORTED_SCHEDULE_MODE", market_result),
            "policy_version": policy.get("policy_version"),
        }

    if market_status != "OPEN":
        return {
            **_blocked(
                f"MARKET_NOT_OPEN: {market_reason}",
                market_result,
            ),
            "policy_version": policy.get("policy_version"),
        }

    return {
        "decision": "ALLOW",
        "provider_decision": "ALLOW",
        "reason": "APPROVED_POLICY_AND_MARKET_OPEN",
        "market_status": market_status,
        "market_reason": market_reason,
        "request_timeout_seconds": policy["request_timeout_seconds"],
        "policy_version": policy.get("policy_version"),
    }


def check_ingestion_gate(
    provider_name: str,
    dataset_name: str,
    calendar_code: str,
    at: datetime | None = None,
) -> dict:
    if at is None:
        at = datetime.now(timezone.utc)

    if at.tzinfo is None or at.utcoffset() is None:
        return _blocked("INVALID_REFERENCE_DATETIME")

    try:
        with engine.connect() as connection:
            source = connection.execute(
                text("""
                    SELECT source_id, is_active
                    FROM evidence.sources
                    WHERE provider_name = :provider
                      AND dataset_name = :dataset
                """),
                {
                    "provider": provider_name,
                    "dataset": dataset_name,
                },
            ).mappings().first()

            if source is None:
                return _blocked("SOURCE_NOT_FOUND")

            policy = connection.execute(
                text("""
                    SELECT
                        policy_version,
                        schedule_mode,
                        request_timeout_seconds,
                        policy_status,
                        effective_from,
                        effective_until
                    FROM evidence.source_availability_policies
                    WHERE source_id = :source_id
                      AND policy_status = 'APPROVED'
                      AND effective_from <= :at
                      AND (effective_until IS NULL OR effective_until > :at)
                    ORDER BY effective_from DESC, policy_version DESC
                    LIMIT 1
                """),
                {
                    "source_id": source["source_id"],
                    "at": at,
                },
            ).mappings().first()

        policy_data = dict(policy) if policy is not None else None

        # Load market calendar independently of Provider schedule mode.
        # Missing or unapproved calendars resolve to UNKNOWN.
        calendar = load_calendar(calendar_code, at)

        return evaluate_gate(
            source_active=source["is_active"],
            policy=policy_data,
            calendar=calendar,
            calendar_code=calendar_code,
            at=at,
        )

    except Exception as exc:
        result = _blocked(
            f"GATE_ERROR: {type(exc).__name__}: {exc}"
        )
        return result
