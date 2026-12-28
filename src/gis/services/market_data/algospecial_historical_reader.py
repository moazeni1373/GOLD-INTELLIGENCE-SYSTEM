"""Read-only, paginated access to AlgoSpecial historical staging data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from gis.db import engine as default_engine


@dataclass(frozen=True, slots=True)
class AlgoSpecialStagingCandle:
    staging_id: UUID
    symbol: str
    timeframe: str
    timestamp_raw: str
    timestamp_naive: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    tick_volume: Decimal | None
    spread_raw: Decimal | None
    source_id: UUID
    source_file_path: str
    source_file_sha256: str
    source_row_number: int

    def __post_init__(self) -> None:
        if self.timestamp_naive.tzinfo is not None:
            raise ValueError("AlgoSpecial timestamp must remain timezone-naive.")


@dataclass(frozen=True, slots=True)
class AlgoSpecialPage:
    items: tuple[AlgoSpecialStagingCandle, ...]
    next_cursor: tuple[datetime, UUID] | None
    total_count: int


class AlgoSpecialHistoricalReader:
    """Read-only reader for the AlgoSpecial staging table."""

    def __init__(self, db_engine: Engine = default_engine):
        self.engine = db_engine

    @staticmethod
    def _validate(
        symbol: str,
        timeframe: str,
        limit: int,
    ) -> tuple[str, str, int]:
        symbol = symbol.strip().upper()
        timeframe = timeframe.strip().upper()

        if not symbol:
            raise ValueError("symbol cannot be empty.")
        if timeframe not in {"M1", "M15"}:
            raise ValueError("timeframe must be M1 or M15.")
        if not 1 <= limit <= 10000:
            raise ValueError("limit must be between 1 and 10000.")

        return symbol, timeframe, limit

    def count(
        self,
        symbol: str = "XAUUSD",
        timeframe: str = "M1",
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> int:
        symbol, timeframe, _ = self._validate(symbol, timeframe, 1)
        self._validate_range(start, end)

        query = text("""
            SELECT COUNT(*)
            FROM market.algospecial_candle_staging
            WHERE symbol = :symbol
              AND timeframe = :timeframe
              AND (CAST(:start AS TIMESTAMP) IS NULL OR timestamp_naive >= CAST(:start AS TIMESTAMP))
              AND (CAST(:end AS TIMESTAMP) IS NULL OR timestamp_naive < CAST(:end AS TIMESTAMP))
        """)

        with self.engine.connect() as conn:
            return int(conn.execute(query, {
                "symbol": symbol,
                "timeframe": timeframe,
                "start": start,
                "end": end,
            }).scalar_one())

    def fetch_page(
        self,
        symbol: str = "XAUUSD",
        timeframe: str = "M1",
        limit: int = 1000,
        cursor: tuple[datetime, UUID] | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> AlgoSpecialPage:
        symbol, timeframe, limit = self._validate(
            symbol, timeframe, limit
        )
        self._validate_range(start, end)

        if cursor is not None:
            cursor_time, cursor_id = cursor
            if cursor_time.tzinfo is not None:
                raise ValueError("Cursor timestamp must be timezone-naive.")
        else:
            cursor_time = None
            cursor_id = None

        query = text("""
            SELECT
                staging_id, symbol, timeframe,
                timestamp_raw, timestamp_naive,
                open_price, high_price, low_price, close_price,
                tick_volume, spread_raw, source_id,
                source_file_path, source_file_sha256,
                source_row_number
            FROM market.algospecial_candle_staging
            WHERE symbol = :symbol
              AND timeframe = :timeframe
              AND (CAST(:start AS TIMESTAMP) IS NULL OR timestamp_naive >= CAST(:start AS TIMESTAMP))
              AND (CAST(:end AS TIMESTAMP) IS NULL OR timestamp_naive < CAST(:end AS TIMESTAMP))
              AND (
                    CAST(:cursor_time AS TIMESTAMP) IS NULL
                    OR (timestamp_naive, staging_id) >
                       (CAST(:cursor_time AS TIMESTAMP), CAST(:cursor_id AS UUID))
              )
            ORDER BY timestamp_naive, staging_id
            LIMIT :limit
        """)

        count_query = text("""
            SELECT COUNT(*)
            FROM market.algospecial_candle_staging
            WHERE symbol = :symbol
              AND timeframe = :timeframe
              AND (CAST(:start AS TIMESTAMP) IS NULL OR timestamp_naive >= CAST(:start AS TIMESTAMP))
              AND (CAST(:end AS TIMESTAMP) IS NULL OR timestamp_naive < CAST(:end AS TIMESTAMP))
        """)

        params = {
            "symbol": symbol,
            "timeframe": timeframe,
            "start": start,
            "end": end,
            "cursor_time": cursor_time,
            "cursor_id": cursor_id,
            "limit": limit,
        }

        with self.engine.connect() as conn:
            rows = conn.execute(query, params).mappings().all()
            total = int(conn.execute(count_query, params).scalar_one())

        items = tuple(
            AlgoSpecialStagingCandle(**dict(row))
            for row in rows
        )

        next_cursor = None
        if len(items) == limit:
            last = items[-1]
            next_cursor = (last.timestamp_naive, last.staging_id)

        return AlgoSpecialPage(
            items=items,
            next_cursor=next_cursor,
            total_count=total,
        )

    def iter_pages(
        self,
        symbol: str = "XAUUSD",
        timeframe: str = "M1",
        page_size: int = 1000,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> Iterator[AlgoSpecialPage]:
        cursor = None

        while True:
            page = self.fetch_page(
                symbol=symbol,
                timeframe=timeframe,
                limit=page_size,
                cursor=cursor,
                start=start,
                end=end,
            )

            if not page.items:
                break

            yield page

            if page.next_cursor is None:
                break

            cursor = page.next_cursor

    @staticmethod
    def _validate_range(
        start: datetime | None,
        end: datetime | None,
    ) -> None:
        for name, value in (("start", start), ("end", end)):
            if value is not None and value.tzinfo is not None:
                raise ValueError(
                    f"{name} must be timezone-naive for AlgoSpecial data."
                )

        if start is not None and end is not None and start >= end:
            raise ValueError("start must be earlier than end.")

