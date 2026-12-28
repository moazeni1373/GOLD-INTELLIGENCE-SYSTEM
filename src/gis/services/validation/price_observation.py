import json
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from gis.db import engine


WARNING_AGE_MINUTES = 15
REJECT_AGE_HOURS = 24
MAX_FUTURE_MINUTES = 5


def _score(value):
    if value is None:
        return None
    return float(value)


def validate_price_observation(
    observation_id: str,
    warning_age_minutes: int = WARNING_AGE_MINUTES,
    reject_age_hours: int = REJECT_AGE_HOURS,
    ingestion_run_id: str | None = None,
) -> dict:
    """
    Validate one market.price_observations record.
    Persists an append-only quality result and updates observation status.
    Associates the evaluation with its ingestion run when provided.
    """

    try:
        UUID(observation_id)
    except ValueError as exc:
        raise ValueError("Invalid observation UUID.") from exc

    if ingestion_run_id is not None:
        try:
            UUID(ingestion_run_id)
        except ValueError as exc:
            raise ValueError("Invalid ingestion_run_id UUID.") from exc

    now = datetime.now(timezone.utc)

    with engine.begin() as connection:
        query = text("""
            SELECT
                p.observation_id,
                p.instrument_id,
                p.source_id,
                p.observed_price,
                p.currency_code,
                p.price_basis,
                p.provider_updated_at,
                p.received_at,
                p.provider_symbol,
                p.raw_payload,
                p.quality_status,
                i.symbol AS instrument_symbol,
                i.quote_currency,
                s.provider_name,

                (
                    SELECT h.reliability_score
                    FROM evidence.source_reliability_history h
                    WHERE h.source_id = s.source_id
                      AND h.valid_from <= :evaluation_time
                      AND (
                          h.valid_until IS NULL
                          OR h.valid_until > :evaluation_time
                      )
                    ORDER BY h.valid_from DESC
                    LIMIT 1
                ) AS historical_reliability_score
            FROM market.price_observations p
            JOIN market.instruments i
              ON i.instrument_id = p.instrument_id
            JOIN evidence.sources s
              ON s.source_id = p.source_id
            WHERE p.observation_id = CAST(:observation_id AS uuid)
            FOR UPDATE OF p
        """)

        row = connection.execute(
            query,
            {
                "observation_id": observation_id,
                "evaluation_time": now,
            },
        ).mappings().one_or_none()

        if row is None:
            raise ValueError(
                f"Price observation not found: {observation_id}"
            )

        rules = []

        def add_rule(code, passed, severity, message, field=None):
            rules.append({
                "rule_code": code,
                "passed": bool(passed),
                "severity": severity,
                "message": message,
                "field": field,
            })

        # 1. Completeness
        payload = row["raw_payload"]
        payload_ok = isinstance(payload, dict) and bool(payload)

        add_rule(
            "RAW_PAYLOAD_PRESENT",
            payload_ok,
            "ERROR",
            "Raw provider payload is present."
            if payload_ok else "Raw provider payload is missing or invalid.",
            "raw_payload",
        )

        symbol_ok = bool(
            row["provider_symbol"]
            and str(row["provider_symbol"]).strip()
        )

        add_rule(
            "PROVIDER_SYMBOL_PRESENT",
            symbol_ok,
            "ERROR",
            "Provider symbol is present."
            if symbol_ok else "Provider symbol is empty.",
            "provider_symbol",
        )

        currency_ok = bool(
            row["currency_code"]
            and str(row["currency_code"]).strip()
        )

        add_rule(
            "CURRENCY_PRESENT",
            currency_ok,
            "ERROR",
            "Currency code is present."
            if currency_ok else "Currency code is empty.",
            "currency_code",
        )

        completeness_score = (
            100.0 if payload_ok and symbol_ok and currency_ok else 0.0
        )

        # 2. Consistency
        quote_currency_ok = (
            row["currency_code"] == row["quote_currency"]
        )

        add_rule(
            "QUOTE_CURRENCY_MATCH",
            quote_currency_ok,
            "ERROR",
            "Observation currency matches instrument quote currency."
            if quote_currency_ok
            else "Observation currency does not match instrument quote currency.",
            "currency_code",
        )

        payload_symbol = (
            payload.get("symbol")
            if isinstance(payload, dict) else None
        )

        provider_symbol_ok = (
            payload_symbol is not None
            and str(payload_symbol).strip().upper()
            == str(row["provider_symbol"]).strip().upper()
        )

        add_rule(
            "PROVIDER_SYMBOL_MATCH",
            provider_symbol_ok,
            "ERROR",
            "Provider symbol matches the symbol in raw payload."
            if provider_symbol_ok
            else "Provider symbol does not match raw payload symbol.",
            "provider_symbol",
        )

        basis_ok = row["price_basis"] in {
            "REFERENCE", "MID", "INDICATIVE"
        }

        add_rule(
            "PRICE_BASIS_VALID",
            basis_ok,
            "ERROR",
            "Price basis is supported."
            if basis_ok else "Unsupported price basis.",
            "price_basis",
        )

        consistency_score = (
            100.0
            if quote_currency_ok and provider_symbol_ok and basis_ok
            else 0.0
        )

        # 3. Price validity
        price = Decimal(row["observed_price"])
        price_ok = price > 0

        add_rule(
            "PRICE_POSITIVE",
            price_ok,
            "ERROR",
            "Observed price is positive."
            if price_ok else "Observed price must be greater than zero.",
            "observed_price",
        )

        # 4. Timeliness
        age_seconds = (
            now - row["provider_updated_at"].astimezone(timezone.utc)
        ).total_seconds()

        age_minutes = age_seconds / 60.0

        if age_minutes < -MAX_FUTURE_MINUTES:
            timeliness_severity = "ERROR"
            timeliness_message = (
                "Provider timestamp is unexpectedly in the future."
            )
            timeliness_score = 0.0
        elif age_minutes < 0:
            timeliness_severity = "WARNING"
            timeliness_message = (
                "Provider timestamp is slightly in the future."
            )
            timeliness_score = 50.0
        elif age_minutes > reject_age_hours * 60:
            timeliness_severity = "ERROR"
            timeliness_message = (
                "Observation exceeds the maximum permitted age."
            )
            timeliness_score = 0.0
        elif age_minutes > warning_age_minutes:
            timeliness_severity = "WARNING"
            timeliness_message = "Observation is older than the warning threshold."
            timeliness_score = 50.0
        else:
            timeliness_severity = "INFO"
            timeliness_message = "Observation is within the freshness threshold."
            timeliness_score = 100.0

        add_rule(
            "OBSERVATION_TIMELINESS",
            timeliness_severity == "INFO",
            timeliness_severity,
            timeliness_message,
            "provider_updated_at",
        )

        # 5. Source reliability
        # Point-in-Time rule: only a historical assessment valid
        # at evaluation_time may contribute to this evaluation.
        reliability = row["historical_reliability_score"]
        reliability_score = _score(reliability)

        reliability_origin = (
            "reliability_history"
            if reliability_score is not None
            else "NO_VALID_HISTORICAL_ASSESSMENT"
        )

        if reliability_score is not None:
            if not 0 <= reliability_score <= 100:
                reliability_score = None
                reliability_origin = "INVALID_HISTORICAL_SCORE"

        # Validation score: price and structural hard checks
        hard_failures = [
            rule for rule in rules
            if rule["severity"] == "ERROR" and not rule["passed"]
        ]

        validation_score = 0.0 if hard_failures else 100.0

        # Final observation status
        if hard_failures:
            quality_status = "REJECTED"
        elif any(rule["severity"] == "WARNING" for rule in rules):
            quality_status = "WARNING"
        else:
            quality_status = "VALID"

        # D-012: five equally weighted components.
        # Do not calculate overall score if any component is unknown.
        components = [
            completeness_score,
            timeliness_score,
            consistency_score,
            reliability_score,
            validation_score,
        ]

        if all(value is not None for value in components):
            overall_score = sum(components) / 5.0

            if overall_score >= 90:
                quality_band = "EXCELLENT"
            elif overall_score >= 80:
                quality_band = "GOOD"
            elif overall_score >= 65:
                quality_band = "MODERATE"
            elif overall_score >= 40:
                quality_band = "POOR"
            else:
                quality_band = "CRITICAL"
        else:
            overall_score = None
            quality_band = None

        details = {
            "engine_version": "1.0.0",
            "evaluation_time": now.isoformat(),
            "observation_id": observation_id,
            "ingestion_run_id": ingestion_run_id,
            "instrument_symbol": row["instrument_symbol"],
            "provider_name": row["provider_name"],
            "observation_age_minutes": round(age_minutes, 2),
            "thresholds": {
                "warning_age_minutes": warning_age_minutes,
                "reject_age_hours": reject_age_hours,
                "max_future_minutes": MAX_FUTURE_MINUTES,
            },
            "source_reliability": {
                "score": reliability_score,
                "origin": reliability_origin,
                "status": (
                    "ASSESSED"
                    if reliability_score is not None
                    else "UNKNOWN"
                ),
            },
            "rules": rules,
            "scoring": {
                "method": "equal_weight_20_percent",
                "components": {
                    "completeness": completeness_score,
                    "timeliness": timeliness_score,
                    "consistency": consistency_score,
                    "source_reliability": reliability_score,
                    "validation": validation_score,
                },
                "overall_score": overall_score,
                "quality_band": quality_band,
            },
        }

        insert_result = text("""
            INSERT INTO system.data_quality_results (
                quality_result_id,
                ingestion_run_id,
                source_id,
                entity_type,
                evaluation_time,
                completeness_score,
                timeliness_score,
                consistency_score,
                source_reliability_score,
                validation_score,
                overall_quality_score,
                quality_band,
                evaluation_details
            )
            VALUES (
                gen_random_uuid(),
                CAST(:ingestion_run_id AS uuid),
                :source_id,
                'PRICE_OBSERVATION',
                :evaluation_time,
                :completeness_score,
                :timeliness_score,
                :consistency_score,
                :source_reliability_score,
                :validation_score,
                :overall_quality_score,
                :quality_band,
                CAST(:evaluation_details AS jsonb)
            )
            RETURNING quality_result_id
        """)

        result = connection.execute(
            insert_result,
            {
                "ingestion_run_id": ingestion_run_id,
                "source_id": row["source_id"],
                "evaluation_time": now,
                "completeness_score": completeness_score,
                "timeliness_score": timeliness_score,
                "consistency_score": consistency_score,
                "source_reliability_score": reliability_score,
                "validation_score": validation_score,
                "overall_quality_score": overall_score,
                "quality_band": quality_band,
                "evaluation_details": json.dumps(details),
            },
        ).mappings().one()

        connection.execute(
            text("""
                UPDATE market.price_observations
                SET quality_status = :quality_status
                WHERE observation_id = CAST(:observation_id AS uuid)
            """),
            {
                "quality_status": quality_status,
                "observation_id": observation_id,
            },
        )

    return {
        "status": "completed",
        "observation_id": observation_id,
        "ingestion_run_id": ingestion_run_id,
        "quality_result_id": str(result["quality_result_id"]),
        "quality_status": quality_status,
        "overall_quality_score": overall_score,
        "quality_band": quality_band,
        "source_reliability_score": reliability_score,
        "observation_age_minutes": round(age_minutes, 2),
        "failed_rules": [
            rule for rule in rules if not rule["passed"]
        ],
    }
