from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

from gis.db import engine as default_engine
from gis.services.market_data.csv_parser import (
    CandleRecord,
    parse_dukascopy_csv,
)
from gis.services.market_data.candle_validator import validate_candles


@dataclass(frozen=True, slots=True)
class IngestionResult:
    file_sha256: str
    archived_file: str
    total_records: int
    inserted_records: int
    unchanged_records: int
    rejected_records: int
    revision_records: int


class CandleIngestionService:
    def __init__(
        self,
        db_engine: Engine | None = None,
        archive_root: str | Path = "data/raw/dukascopy",
    ) -> None:
        self.engine = db_engine or default_engine
        self.archive_root = Path(archive_root)

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _archive(
        self,
        source_file: Path,
        sha256: str,
        instrument_symbol: str,
        timeframe: str,
        price_type: str,
        source_id: uuid.UUID,
    ) -> Path:
        now = datetime.now(timezone.utc)
        directory = (
            self.archive_root
            / instrument_symbol.lower()
            / timeframe
            / price_type.lower()
            / now.strftime("%Y")
            / now.strftime("%m")
        )
        directory.mkdir(parents=True, exist_ok=True)

        archived_file = directory / f"{sha256}.csv"
        manifest_file = directory / f"{sha256}.json"

        if not archived_file.exists():
            temporary_file = directory / f".{sha256}.tmp"
            shutil.copyfile(source_file, temporary_file)
            os.replace(temporary_file, archived_file)

        manifest = {
            "provider": "Dukascopy",
            "instrument": instrument_symbol,
            "timeframe": timeframe,
            "price_type": price_type,
            "source_id": str(source_id),
            "original_filename": source_file.name,
            "sha256": sha256,
            "received_at": now.isoformat(),
        }

        if not manifest_file.exists():
            temporary_manifest = directory / f".{sha256}.json.tmp"
            temporary_manifest.write_text(
                json.dumps(manifest, indent=2),
                encoding="utf-8",
            )
            os.replace(temporary_manifest, manifest_file)

        return archived_file

    def ingest_csv(
        self,
        file_path: str | Path,
        instrument_id: uuid.UUID,
        source_id: uuid.UUID,
        instrument_symbol: str = "XAUUSD",
        price_type: str = "BID",
    ) -> IngestionResult:
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(path)

        price_type = price_type.upper()
        if price_type not in {"BID", "ASK"}:
            raise ValueError("price_type must be BID or ASK")

        sha256 = self._sha256(path)
        records = parse_dukascopy_csv(path, price_type)
        validation = validate_candles(records)

        if validation.rejected_count:
            raise ValueError(
                "CSV validation failed; no candles were inserted. "
                + " | ".join(validation.errors[:10])
            )

        archived = self._archive(
            path,
            sha256,
            instrument_symbol,
            "1m",
            price_type,
            source_id,
        )

        inserted = 0
        unchanged = 0
        revisions = 0

        lock_key = (
            f"{instrument_id}:{source_id}:1m:{price_type}"
        )

        with self.engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": lock_key},
            )

            source = connection.execute(
                text(
                    """
                    SELECT source_id
                    FROM evidence.sources
                    WHERE source_id = :source_id
                      AND is_active = TRUE
                    """
                ),
                {"source_id": source_id},
            ).first()

            if source is None:
                raise ValueError(
                    "Source does not exist or is not active in evidence.sources"
                )

            instrument = connection.execute(
                text(
                    """
                    SELECT instrument_id
                    FROM market.instruments
                    WHERE instrument_id = :instrument_id
                """
                ),
                {"instrument_id": instrument_id},
            ).first()

            if instrument is None:
                raise ValueError("Instrument does not exist")

            for candle in validation.valid_records:
                existing = connection.execute(
                    text(
                        """
                        SELECT
                            revision_number,
                            open_price,
                            high_price,
                            low_price,
                            close_price,
                            volume
                        FROM market.candles
                        WHERE instrument_id = :instrument_id
                          AND source_id = :source_id
                          AND timeframe = '1m'
                          AND open_time = :open_time
                          AND price_type = :price_type
                        ORDER BY revision_number DESC
                        LIMIT 1
                        """
                    ),
                    {
                        "instrument_id": instrument_id,
                        "source_id": source_id,
                        "open_time": candle.open_time,
                        "price_type": price_type,
                    },
                ).mappings().first()

                if existing is not None:
                    unchanged_values = (
                        existing["open_price"] == candle.open_price
                        and existing["high_price"] == candle.high_price
                        and existing["low_price"] == candle.low_price
                        and existing["close_price"] == candle.close_price
                        and existing["volume"] == candle.volume
                    )

                    if unchanged_values:
                        unchanged += 1
                        continue

                    revision_number = existing["revision_number"] + 1
                    revisions += 1
                else:
                    revision_number = 1

                connection.execute(
                    text(
                        """
                        INSERT INTO market.candles (
                            instrument_id,
                            source_id,
                            timeframe,
                            open_time,
                            close_time,
                            open_price,
                            high_price,
                            low_price,
                            close_price,
                            volume,
                            price_type,
                            volume_type,
                            data_origin,
                            source_timeframe,
                            quality_status,
                            revision_number
                        )
                        VALUES (
                            :instrument_id,
                            :source_id,
                            '1m',
                            :open_time,
                            :close_time,
                            :open_price,
                            :high_price,
                            :low_price,
                            :close_price,
                            :volume,
                            :price_type,
                            'REPORTED',
                            'DIRECT',
                            NULL,
                            'VALID',
                            :revision_number
                        )
                        """
                    ),
                    {
                        "instrument_id": instrument_id,
                        "source_id": source_id,
                        "open_time": candle.open_time,
                        "close_time": candle.close_time,
                        "open_price": candle.open_price,
                        "high_price": candle.high_price,
                        "low_price": candle.low_price,
                        "close_price": candle.close_price,
                        "volume": candle.volume,
                        "price_type": price_type,
                        "revision_number": revision_number,
                    },
                )
                inserted += 1

        return IngestionResult(
            file_sha256=sha256,
            archived_file=str(archived),
            total_records=len(records),
            inserted_records=inserted,
            unchanged_records=unchanged,
            rejected_records=validation.rejected_count,
            revision_records=revisions,
        )
