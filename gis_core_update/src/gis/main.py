from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from gis.db import check_database, engine

app = FastAPI(
    title="Gold Intelligence System API",
    version="0.2.0",
    description="Read-only Unified Data API for GIS agents and services.",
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
        return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}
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
            status_code=422, detail="start_time must be earlier than end_time"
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
        return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503, detail="Could not retrieve data sources"
        ) from exc
