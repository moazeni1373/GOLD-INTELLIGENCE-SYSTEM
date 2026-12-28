from datetime import datetime, timezone
from pathlib import Path
import json
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from gis.db import check_database, engine
from gis.services.validation.price_observation import (
    validate_price_observation,
)
from gis.agents.contracts import AgentMessage, MessageType
from gis.agents.runtime import AgentRuntime
from gis.agents.handlers.candle_analyst import register_candle_analyst
from gis.agents.handlers.market_structure import register_market_structure
from gis.agents.handlers.macro_geopolitical import register_macro_geopolitical
from gis.agents.handlers.institutional_positioning import register_institutional_positioning
from gis.agents.handlers.global_capital_intelligence import register_global_capital_intelligence
from gis.agents.handlers.liquidity_order_flow import register_liquidity_order_flow


from gis.agents.handlers.market_psychology import register_market_psychology

from gis.agents.handlers.ebi_shahin import register_ebi_shahin

app = FastAPI(
    title="Gold Intelligence System API",
    version="0.5.0",
    description=(
        "Unified Data API for GIS agents and services. "
        "Provides market data retrieval, evidence access, "
        "controlled data quality validation, and source monitoring."
    ),
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "gis-api"}


@app.get("/health/database")
def database_health() -> dict[str, str]:
    try:
        return check_database()
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503, detail="Database connection failed"
        ) from exc


@app.get("/api/v1/market/instruments")
def list_instruments(
    active_only: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    statement = text(
        """
        SELECT
            instrument_id, symbol, name, instrument_type,
            exchange_code, market_name, quote_currency,
            market_timezone, is_active, created_at, updated_at
        FROM market.instruments
        WHERE (:active_only = FALSE OR is_active = TRUE)
        ORDER BY symbol
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "active_only": active_only,
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503, detail="Could not retrieve instruments"
        ) from exc


@app.get("/api/v1/market/candles")
def get_candles(
    instrument_symbol: str = Query(min_length=1, max_length=50),
    timeframe: str = Query(min_length=1, max_length=10),
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    price_type: str = Query(default="LAST", min_length=1, max_length=10),
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    if start_time and end_time and start_time >= end_time:
        raise HTTPException(
            status_code=422,
            detail="start_time must be earlier than end_time",
        )

    statement = text(
        """
        SELECT
            c.candle_id,
            i.symbol AS instrument_symbol,
            c.timeframe,
            c.open_time,
            c.close_time,
            c.open_price,
            c.high_price,
            c.low_price,
            c.close_price,
            c.volume,
            c.price_type,
            c.volume_type,
            c.data_origin,
            c.source_timeframe,
            c.quality_status,
            c.revision_number,
            c.created_at,
            s.source_id,
            s.provider_name,
            s.dataset_name
        FROM market.candles AS c
        JOIN market.instruments AS i
          ON i.instrument_id = c.instrument_id
        JOIN evidence.sources AS s
          ON s.source_id = c.source_id
        WHERE i.symbol = :instrument_symbol
          AND c.timeframe = :timeframe
          AND c.price_type = :price_type
          AND (:start_time IS NULL OR c.open_time >= :start_time)
          AND (:end_time IS NULL OR c.open_time < :end_time)
        ORDER BY c.open_time ASC, c.revision_number ASC
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "instrument_symbol": instrument_symbol,
                    "timeframe": timeframe,
                    "price_type": price_type,
                    "start_time": start_time,
                    "end_time": end_time,
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "instrument_symbol": instrument_symbol,
            "timeframe": timeframe,
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503, detail="Could not retrieve candles"
        ) from exc


@app.get("/api/v1/market/price-observations")
def get_price_observations(
    instrument_symbol: str | None = Query(
        default=None, min_length=1, max_length=50
    ),
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    if start_time and end_time and start_time >= end_time:
        raise HTTPException(
            status_code=422,
            detail="start_time must be earlier than end_time",
        )

    statement = text(
        """
        SELECT
            p.observation_id,
            i.symbol AS instrument_symbol,
            i.name AS instrument_name,
            p.observed_price,
            p.currency_code,
            p.price_basis,
            p.provider_updated_at,
            p.received_at,
            p.quality_status,
            s.source_id,
            s.provider_name,
            s.dataset_name
        FROM market.price_observations AS p
        JOIN market.instruments AS i
          ON i.instrument_id = p.instrument_id
        JOIN evidence.sources AS s
          ON s.source_id = p.source_id
        WHERE (
            CAST(:instrument_symbol AS varchar(50)) IS NULL
            OR i.symbol = CAST(:instrument_symbol AS varchar(50))
        )
          AND (
            CAST(:start_time AS timestamptz) IS NULL
            OR p.provider_updated_at >= CAST(:start_time AS timestamptz)
        )
          AND (
            CAST(:end_time AS timestamptz) IS NULL
            OR p.provider_updated_at < CAST(:end_time AS timestamptz)
        )
        ORDER BY p.provider_updated_at DESC, p.received_at DESC
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "instrument_symbol": instrument_symbol,
                    "start_time": start_time,
                    "end_time": end_time,
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "instrument_symbol": instrument_symbol,
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve price observations",
        ) from exc


@app.post(
    "/api/v1/market/price-observations/{observation_id}/validate"
)
def validate_observation(observation_id: UUID) -> dict[str, Any]:
    """
    Execute quality validation for one price observation.
    Persists a new quality evaluation and updates its current status.
    """
    try:
        return validate_price_observation(str(observation_id))

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not validate price observation",
        ) from exc


@app.get(
    "/api/v1/market/price-observations/{observation_id}/quality-history"
)
def get_observation_quality_history(
    observation_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """
    Retrieve append-only quality evaluation history for one observation.
    """
    statement = text(
        """
        SELECT
            q.quality_result_id,
            q.source_id,
            q.entity_type,
            q.evaluation_time,
            q.completeness_score,
            q.timeliness_score,
            q.consistency_score,
            q.source_reliability_score,
            q.validation_score,
            q.overall_quality_score,
            q.quality_band,
            q.evaluation_details
        FROM system.data_quality_results AS q
        WHERE q.entity_type = 'PRICE_OBSERVATION'
          AND q.evaluation_details->>'observation_id' = :observation_id
        ORDER BY q.evaluation_time DESC
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            observation_exists = connection.execute(
                text(
                    """
                    SELECT 1
                    FROM market.price_observations
                    WHERE observation_id = CAST(:observation_id AS uuid)
                    """
                ),
                {"observation_id": str(observation_id)},
            ).scalar_one_or_none()

            if observation_exists is None:
                raise HTTPException(
                    status_code=404,
                    detail="Price observation not found",
                )

            rows = connection.execute(
                statement,
                {
                    "observation_id": str(observation_id),
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "observation_id": str(observation_id),
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve quality history",
        ) from exc


@app.get("/api/v1/evidence/sources")
def list_sources(
    active_only: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    statement = text(
        """
        SELECT
            source_id, provider_name, dataset_name, source_type,
            access_method, reliability_score, license_status,
            website_url, is_active, created_at, updated_at
        FROM evidence.sources
        WHERE (:active_only = FALSE OR is_active = TRUE)
        ORDER BY provider_name, dataset_name
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "active_only": active_only,
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve data sources",
        ) from exc


# ---------------------------------------------------------------------
# SOURCE MONITORING API
# ---------------------------------------------------------------------


@app.get("/api/v1/monitoring/sources")
def get_monitored_sources(
    active_only: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """
    Return the latest monitoring state, effective policy,
    and active alerts for each data source.
    """

    statement = text(
        """
        SELECT
            s.source_id,
            s.provider_name,
            s.dataset_name,
            s.source_type,
            s.access_method,
            s.is_active,

            h.health_id,
            h.health_status,
            h.checked_at,
            h.response_time_ms,
            h.consecutive_failures,
            h.last_success_at,
            h.last_error,

            h.details->>'freshness_status' AS freshness_status,
            h.details->>'age_seconds' AS data_age_seconds,
            h.details->>'provider_timestamp' AS provider_timestamp,

            p.policy_version,
            p.schedule_mode,
            p.polling_interval_seconds,
            p.freshness_warning_seconds,
            p.stale_threshold_seconds,
            p.policy_status,

            COALESCE(a.active_alerts, '[]'::jsonb) AS active_alerts

        FROM evidence.sources s

        LEFT JOIN LATERAL (
            SELECT
                sh.health_id,
                sh.health_status,
                sh.checked_at,
                sh.response_time_ms,
                sh.consecutive_failures,
                sh.last_success_at,
                sh.last_error,
                sh.details
            FROM system.source_health sh
            WHERE sh.source_id = s.source_id
            ORDER BY sh.checked_at DESC
            LIMIT 1
        ) h ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                sp.policy_version,
                sp.schedule_mode,
                sp.polling_interval_seconds,
                sp.freshness_warning_seconds,
                sp.stale_threshold_seconds,
                sp.policy_status
            FROM evidence.source_availability_policies sp
            WHERE sp.source_id = s.source_id
              AND sp.policy_status = 'APPROVED'
              AND sp.effective_from <= NOW()
              AND (
                  sp.effective_until IS NULL
                  OR sp.effective_until > NOW()
              )
            ORDER BY sp.policy_version DESC
            LIMIT 1
        ) p ON TRUE

        LEFT JOIN LATERAL (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'alert_id', sa.alert_id,
                    'severity', sa.severity,
                    'alert_status', sa.alert_status,
                    'title', sa.title,
                    'description', sa.description,
                    'triggered_at', sa.triggered_at
                )
                ORDER BY sa.triggered_at DESC
            ) AS active_alerts
            FROM system.system_alerts sa
            WHERE sa.alert_type = 'SOURCE_HEALTH'
              AND sa.entity_type = 'SOURCE'
              AND sa.entity_id = s.source_id::text
              AND sa.alert_status IN ('OPEN', 'ACKNOWLEDGED')
        ) a ON TRUE

        WHERE (:active_only = FALSE OR s.is_active = TRUE)

        ORDER BY s.provider_name, s.dataset_name
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "active_only": active_only,
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve source monitoring status",
        ) from exc


@app.get("/api/v1/monitoring/sources/{source_id}/history")
def get_source_health_history(
    source_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """
    Retrieve append-only health monitoring history for one source.
    """

    statement = text(
        """
        SELECT
            health_id,
            source_id,
            health_status,
            checked_at,
            response_time_ms,
            consecutive_failures,
            last_success_at,
            last_error,
            details
        FROM system.source_health
        WHERE source_id = CAST(:source_id AS uuid)
        ORDER BY checked_at DESC
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            source_exists = connection.execute(
                text("""
                    SELECT 1
                    FROM evidence.sources
                    WHERE source_id = CAST(:source_id AS uuid)
                """),
                {"source_id": str(source_id)},
            ).scalar_one_or_none()

            if source_exists is None:
                raise HTTPException(
                    status_code=404,
                    detail="Data source not found",
                )

            rows = connection.execute(
                statement,
                {
                    "source_id": str(source_id),
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "source_id": str(source_id),
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve source health history",
        ) from exc


@app.get("/api/v1/monitoring/alerts")
def get_monitoring_alerts(
    active_only: bool = True,
    severity: str | None = Query(
        default=None,
        pattern="^(INFO|WARNING|ERROR|CRITICAL)$",
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """
    Retrieve source health alerts, including their current status.
    """

    statement = text(
        """
        SELECT
            a.alert_id,
            a.alert_type,
            a.severity,
            a.alert_status,
            a.title,
            a.description,
            a.entity_type,
            a.entity_id,
            a.triggered_at,
            a.acknowledged_by,
            a.acknowledged_at,
            a.resolved_at,
            a.resolution_notes,
            a.metadata,
            s.provider_name,
            s.dataset_name
        FROM system.system_alerts a
        LEFT JOIN evidence.sources s
          ON a.entity_type = 'SOURCE'
         AND a.entity_id = s.source_id::text
        WHERE a.alert_type = 'SOURCE_HEALTH'
          AND (
              :active_only = FALSE
              OR a.alert_status IN ('OPEN', 'ACKNOWLEDGED')
          )
          AND (
              CAST(:severity AS varchar(20)) IS NULL
              OR a.severity = CAST(:severity AS varchar(20))
          )
        ORDER BY a.triggered_at DESC
        LIMIT :limit OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "active_only": active_only,
                    "severity": severity,
                    "limit": limit,
                    "offset": offset,
                },
            ).mappings().all()

        return {
            "items": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve monitoring alerts",
        ) from exc





@app.get("/api/v1/market-data/historical-quality")
def get_historical_quality_report() -> dict[str, Any]:
    """Return the latest read-only AlgoSpecial historical quality report."""

    project_root = Path(__file__).resolve().parents[2]
    report_path = (
        project_root
        / "data"
        / "reports"
        / "algospecial_m1_independent_quality.json"
    )

    if not report_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Historical quality report is not available.",
        )

    try:
        with report_path.open("r", encoding="utf-8") as file:
            report = json.load(file)

        if not isinstance(report, dict):
            raise ValueError("Invalid report structure")

        return report

    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not read historical quality report.",
        ) from exc

@app.post("/api/v1/agents/candle-analyst/run")
def run_candle_analyst() -> dict[str, Any]:
    """Execute Amelia Carter against the unified data access layer."""

    now = datetime.now(timezone.utc)

    message = AgentMessage(
        message_id=str(uuid4()),
        conversation_id=str(uuid4()),
        sender_id="gis_dashboard",
        recipient_id="candle_analyst",
        message_type=MessageType.USER_REQUEST,
        content="Analyze the available XAUUSD candle data and report data-backed findings.",
        created_at=now,
    )

    try:
        runtime = AgentRuntime()
        register_candle_analyst(runtime)

        register_market_structure(runtime)
        register_macro_geopolitical(runtime)
        register_market_psychology(runtime)
        register_ebi_shahin(runtime)
        register_institutional_positioning(runtime)
        register_global_capital_intelligence(runtime)
        register_liquidity_order_flow(runtime)
        result = runtime.execute(
            "candle_analyst",
            message,
        )

        output = result.output

        return {
            "run_id": result.run_id,
            "agent_id": result.agent_id,
            "status": result.status.value,
            "error": result.error,
            "started_at": result.started_at.isoformat(),
            "completed_at": result.completed_at.isoformat(),
            "duration_ms": round(result.duration_ms, 2),
            "output": None if output is None else {
                "run_id": output.run_id,
                "agent_id": output.agent_id,
                "status": output.status.value,
                "summary": output.summary,
                "findings": list(output.findings),
                "limitations": list(output.limitations),
                "confidence": output.confidence,
                "created_at": output.created_at.isoformat(),
                "evidence": [
                    {
                        "evidence_id": item.evidence_id,
                        "source_id": item.source_id,
                        "observed_at": (
                            item.observed_at.isoformat()
                            if item.observed_at else None
                        ),
                        "description": item.description,
                    }
                    for item in output.evidence
                ],
            },
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Amelia execution failed.",
        ) from exc






