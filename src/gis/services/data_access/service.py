"""Controlled, read-only data access for GIS agents."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from gis.db import engine as default_engine
from gis.services.data_access.contracts import (
    CandleData,
    EvidenceData,
    PriceObservationData,
    require_aware,
)
from gis.services.data_access.policies import (
    EVIDENCE_REGISTRY,
    MARKET_CANDLES,
    PRICE_OBSERVATIONS,
    ALGOSPECIAL_STAGING,
    require_access,
)


class DataAccessService:
    def __init__(self, db_engine: Engine | None = None) -> None:
        self._engine = db_engine or default_engine

    @staticmethod
    def _as_of(value: datetime | None) -> datetime:
        result = value or datetime.now(timezone.utc)
        require_aware(result, "as_of")
        return result

    @staticmethod
    def _validate_range(
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> None:
        if start_time is not None:
            require_aware(start_time, "start_time")

        if end_time is not None:
            require_aware(end_time, "end_time")

        if start_time and end_time and start_time >= end_time:
            raise ValueError("start_time must be earlier than end_time.")

    def get_candles(
        self,
        agent_id: str,
        instrument_symbol: str,
        timeframe: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        as_of: datetime | None = None,
        price_type: str = "LAST",
        limit: int = 500,
    ) -> tuple[CandleData, ...]:
        require_access(agent_id, MARKET_CANDLES)

        if not instrument_symbol.strip() or not timeframe.strip():
            raise ValueError("Instrument symbol and timeframe are required.")

        if not 1 <= limit <= 5000:
            raise ValueError("limit must be between 1 and 5000.")

        self._validate_range(start_time, end_time)
        point_in_time = self._as_of(as_of)

        statement = text("""
            WITH ranked_candles AS (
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
                    s.dataset_name,
                    ROW_NUMBER() OVER (
                        PARTITION BY
                            c.instrument_id,
                            c.timeframe,
                            c.open_time,
                            c.price_type
                        ORDER BY
                            c.revision_number DESC,
                            c.created_at DESC
                    ) AS revision_rank
                FROM market.candles c
                JOIN market.instruments i
                  ON i.instrument_id = c.instrument_id
                JOIN evidence.sources s
                  ON s.source_id = c.source_id
                WHERE i.symbol = :instrument_symbol
                  AND c.timeframe = :timeframe
                  AND c.price_type = :price_type
                  AND c.created_at <= :as_of
                  AND c.close_time <= :as_of
                  AND (
                      CAST(:start_time AS timestamptz) IS NULL
                      OR c.open_time >= :start_time
                  )
                  AND (
                      CAST(:end_time AS timestamptz) IS NULL
                      OR c.open_time < :end_time
                  )
            )
            SELECT *
            FROM ranked_candles
            WHERE revision_rank = 1
            ORDER BY open_time ASC
            LIMIT :limit
        """)

        with self._engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "instrument_symbol": instrument_symbol,
                    "timeframe": timeframe,
                    "price_type": price_type,
                    "start_time": start_time,
                    "end_time": end_time,
                    "as_of": point_in_time,
                    "limit": limit,
                },
            ).mappings().all()

        return tuple(
            CandleData(
                candle_id=row["candle_id"],
                instrument_symbol=row["instrument_symbol"],
                timeframe=row["timeframe"],
                open_time=row["open_time"],
                close_time=row["close_time"],
                open_price=row["open_price"],
                high_price=row["high_price"],
                low_price=row["low_price"],
                close_price=row["close_price"],
                volume=row["volume"],
                price_type=row["price_type"],
                volume_type=row["volume_type"],
                data_origin=row["data_origin"],
                source_timeframe=row["source_timeframe"],
                quality_status=row["quality_status"],
                revision_number=row["revision_number"],
                created_at=row["created_at"],
                source_id=row["source_id"],
                provider_name=row["provider_name"],
                dataset_name=row["dataset_name"],
            )
            for row in rows
        )


    def get_algospecial_staging_candles(
        self,
        agent_id: str,
        instrument_symbol: str = "XAUUSD",
        timeframe: str = "M1",
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 1000,
    ):
        """Read quarantined AlgoSpecial data without normalizing its semantics."""
        require_access(agent_id, ALGOSPECIAL_STAGING)

        from gis.services.market_data.algospecial_historical_reader import (
            AlgoSpecialHistoricalReader,
        )

        if start_time is not None and (
            start_time.tzinfo is not None or start_time.utcoffset() is not None
        ):
            raise ValueError("Staging start_time must be timezone-naive.")

        if end_time is not None and (
            end_time.tzinfo is not None or end_time.utcoffset() is not None
        ):
            raise ValueError("Staging end_time must be timezone-naive.")

        reader = AlgoSpecialHistoricalReader(self._engine)
        page = reader.fetch_page(
            symbol=instrument_symbol,
            timeframe=timeframe,
            limit=limit,
            start=start_time,
            end=end_time,
        )
        return page.items

    def get_price_observations(
        self,
        agent_id: str,
        *,
        instrument_symbol: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        as_of: datetime | None = None,
        limit: int = 100,
    ) -> tuple[PriceObservationData, ...]:
        require_access(agent_id, PRICE_OBSERVATIONS)

        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000.")

        self._validate_range(start_time, end_time)
        point_in_time = self._as_of(as_of)

        statement = text("""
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
            FROM market.price_observations p
            JOIN market.instruments i
              ON i.instrument_id = p.instrument_id
            JOIN evidence.sources s
              ON s.source_id = p.source_id
            WHERE (
                CAST(:instrument_symbol AS varchar(50)) IS NULL
                OR i.symbol = :instrument_symbol
            )
              AND p.received_at <= :as_of
              AND p.provider_updated_at <= :as_of
              AND (
                  CAST(:start_time AS timestamptz) IS NULL
                  OR p.provider_updated_at >= :start_time
              )
              AND (
                  CAST(:end_time AS timestamptz) IS NULL
                  OR p.provider_updated_at < :end_time
              )
            ORDER BY p.provider_updated_at DESC, p.received_at DESC
            LIMIT :limit
        """)

        with self._engine.connect() as connection:
            rows = connection.execute(
                statement,
                {
                    "instrument_symbol": instrument_symbol,
                    "start_time": start_time,
                    "end_time": end_time,
                    "as_of": point_in_time,
                    "limit": limit,
                },
            ).mappings().all()

        return tuple(
            PriceObservationData(
                observation_id=row["observation_id"],
                instrument_symbol=row["instrument_symbol"],
                instrument_name=row["instrument_name"],
                observed_price=row["observed_price"],
                currency_code=row["currency_code"],
                price_basis=row["price_basis"],
                provider_updated_at=row["provider_updated_at"],
                received_at=row["received_at"],
                quality_status=row["quality_status"],
                source_id=row["source_id"],
                provider_name=row["provider_name"],
                dataset_name=row["dataset_name"],
            )
            for row in rows
        )

    def get_evidence(
        self,
        agent_id: str,
        *,
        as_of: datetime | None = None,
        limit: int = 100,
    ) -> tuple[EvidenceData, ...]:
        require_access(agent_id, EVIDENCE_REGISTRY)

        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000.")

        point_in_time = self._as_of(as_of)

        # Manual evidence is excluded until a verifiable approval link
        # between evidence_items and manual.submissions is implemented.
        statement = text("""
            SELECT
                evidence_id,
                source_id,
                evidence_type,
                title,
                description,
                original_uri,
                published_at,
                observed_at,
                ingested_at,
                language_code,
                metadata
            FROM evidence.evidence_items
            WHERE source_id IS NOT NULL
              AND ingested_at <= :as_of
              AND evidence_type NOT ILIKE '%MANUAL%'
              AND NOT (metadata ? 'submission_id')
            ORDER BY ingested_at DESC
            LIMIT :limit
        """)

        with self._engine.connect() as connection:
            rows = connection.execute(
                statement,
                {"as_of": point_in_time, "limit": limit},
            ).mappings().all()

        return tuple(
            EvidenceData(
                evidence_id=row["evidence_id"],
                source_id=row["source_id"],
                evidence_type=row["evidence_type"],
                title=row["title"],
                description=row["description"],
                original_uri=row["original_uri"],
                published_at=row["published_at"],
                observed_at=row["observed_at"],
                ingested_at=row["ingested_at"],
                language_code=row["language_code"],
                metadata=dict(row["metadata"] or {}),
            )
            for row in rows
        )
