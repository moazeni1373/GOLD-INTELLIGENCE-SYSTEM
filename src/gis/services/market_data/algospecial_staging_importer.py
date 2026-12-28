from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from gis.db import engine


PROJECT_ROOT = Path.cwd()
ARCHIVE_ROOT = PROJECT_ROOT / "data" / "raw" / "algospecial"
BATCH_SIZE = 1000

UPSERT_SOURCE = text("""
    INSERT INTO evidence.sources (
        source_id, provider_name, dataset_name, source_type,
        access_method, reliability_score, license_status,
        website_url, is_active, created_at, updated_at
    )
    VALUES (
        :source_id, 'AlgoSpecial', 'XAUUSD Historical OHLC Archive',
        'COMMERCIAL', 'FILE', NULL, 'UNVERIFIED',
        'https://www.algospecial.com', TRUE, NOW(), NOW()
    )
    ON CONFLICT (provider_name, dataset_name)
    DO UPDATE SET updated_at = NOW()
    RETURNING source_id
""")

INSERT_ROW = text("""
    INSERT INTO market.algospecial_candle_staging (
        staging_id, instrument_id, source_id,
        symbol, timeframe, timestamp_raw, timestamp_naive,
        open_price, high_price, low_price, close_price,
        tick_volume, spread_raw,
        source_file_path, source_file_sha256, source_row_number,
        raw_payload
    )
    VALUES (
        :staging_id, :instrument_id, :source_id,
        :symbol, :timeframe, :timestamp_raw, :timestamp_naive,
        :open_price, :high_price, :low_price, :close_price,
        :tick_volume, :spread_raw,
        :source_file_path, :source_file_sha256, :source_row_number,
        CAST(:raw_payload AS jsonb)
    )
    ON CONFLICT (source_file_sha256, source_row_number)
    DO NOTHING
""")


def decimal_value(value, field, nullable=False):
    if value is None or str(value).strip() == "":
        if nullable:
            return None
        raise ValueError(f"Missing {field}")

    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc

    if not result.is_finite():
        raise ValueError(f"Non-finite {field}")

    return result


def parse_row(row):
    required = ("Timestamp", "Open", "High", "Low", "Close")
    if not isinstance(row, dict):
        raise ValueError("Row is not an object")

    missing = [key for key in required if key not in row]
    if missing:
        raise ValueError(f"Missing fields: {missing}")

    timestamp_raw = str(row["Timestamp"])
    timestamp = datetime.strptime(timestamp_raw, "%Y.%m.%d %H:%M:%S")

    o = decimal_value(row["Open"], "Open")
    h = decimal_value(row["High"], "High")
    low = decimal_value(row["Low"], "Low")
    c = decimal_value(row["Close"], "Close")

    if min(o, h, low, c) <= 0:
        raise ValueError("Non-positive OHLC")

    if h < max(o, c, low) or low > min(o, c, h):
        raise ValueError("Invalid OHLC relationship")

    volume = decimal_value(row.get("TickVolume"), "TickVolume", True)
    spread = decimal_value(row.get("Spread"), "Spread", True)

    if volume is not None and volume < 0:
        raise ValueError("Negative TickVolume")
    if spread is not None and spread < 0:
        raise ValueError("Negative Spread")

    return timestamp_raw, timestamp, o, h, low, c, volume, spread


def main():
    if not ARCHIVE_ROOT.is_dir():
        raise RuntimeError(f"Archive directory not found: {ARCHIVE_ROOT}")

    with engine.begin() as conn:
        instrument_id = conn.execute(
            text("""
                SELECT instrument_id
                FROM market.instruments
                WHERE symbol = 'XAUUSD' AND is_active = TRUE
                ORDER BY created_at
                LIMIT 1
            """)
        ).scalar_one_or_none()

        if instrument_id is None:
            raise RuntimeError("Active XAUUSD instrument not found")

        source_id = conn.execute(
            UPSERT_SOURCE,
            {"source_id": str(uuid4())},
        ).scalar_one()

    files_seen = 0
    candidate_files = 0
    files_imported = 0
    files_skipped = 0
    invalid_files = 0
    records_seen = 0
    inserted = 0
    duplicates = 0
    invalid_rows = 0
    batch = []

    def flush(conn):
        nonlocal inserted, duplicates, batch
        if not batch:
            return
        result = conn.execute(INSERT_ROW, batch)
        added = max(result.rowcount or 0, 0)
        inserted += added
        duplicates += len(batch) - added
        batch = []

    json_files = sorted(ARCHIVE_ROOT.rglob("*.json"))
    files_seen = len(json_files)

    print(f"JSON FILES FOUND: {files_seen}")
    print("Starting archive inspection and import...")

    with engine.begin() as conn:
        for file_path in json_files:
            try:
                payload = json.loads(file_path.read_text(encoding="utf-8-sig"))

                if not isinstance(payload, dict):
                    files_skipped += 1
                    continue

                rows = payload.get("data")
                symbol = str(payload.get("symbol", "")).upper()
                timeframe = str(payload.get("timeframe", "")).upper()

                if (
                    symbol != "XAUUSD"
                    or timeframe not in {"M1", "M15"}
                    or not isinstance(rows, list)
                ):
                    files_skipped += 1
                    continue

                candidate_files += 1

                if payload.get("rows") != len(rows):
                    invalid_files += 1
                    continue

                file_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
                relative_path = str(file_path.relative_to(PROJECT_ROOT))

                file_valid = True
                file_batch = []

                for row_number, row in enumerate(rows, start=1):
                    records_seen += 1

                    try:
                        parsed = parse_row(row)
                        timestamp_raw, timestamp, o, h, low, c, volume, spread = parsed

                        file_batch.append({
                            "staging_id": str(uuid4()),
                            "instrument_id": instrument_id,
                            "source_id": source_id,
                            "symbol": symbol,
                            "timeframe": timeframe,
                            "timestamp_raw": timestamp_raw,
                            "timestamp_naive": timestamp,
                            "open_price": o,
                            "high_price": h,
                            "low_price": low,
                            "close_price": c,
                            "tick_volume": volume,
                            "spread_raw": spread,
                            "source_file_path": relative_path,
                            "source_file_sha256": file_hash,
                            "source_row_number": row_number,
                            "raw_payload": json.dumps(
                                row, ensure_ascii=False, separators=(",", ":")
                            ),
                        })

                    except (ValueError, TypeError, KeyError) as exc:
                        invalid_rows += 1
                        file_valid = False
                        if invalid_rows <= 10:
                            print(
                                f"INVALID ROW: {relative_path} "
                                f"row={row_number}: {exc}"
                            )

                    if len(file_batch) >= BATCH_SIZE:
                        batch.extend(file_batch)
                        file_batch.clear()
                        flush(conn)

                batch.extend(file_batch)
                flush(conn)

                if file_valid:
                    files_imported += 1
                else:
                    invalid_files += 1

            except Exception as exc:
                invalid_files += 1
                print(f"FILE ERROR: {file_path.name}: {exc}")

    with engine.connect() as conn:
        db_count = conn.execute(text("""
            SELECT COUNT(*)
            FROM market.algospecial_candle_staging
            WHERE source_id = :source_id
        """), {"source_id": source_id}).scalar_one()

        time_range = conn.execute(text("""
            SELECT MIN(timestamp_naive), MAX(timestamp_naive)
            FROM market.algospecial_candle_staging
            WHERE source_id = :source_id
        """), {"source_id": source_id}).one()

    print("\n========== IMPORT REPORT ==========")
    print(f"Source ID:       {source_id}")
    print(f"Files found:     {files_seen}")
    print(f"Candidate files: {candidate_files}")
    print(f"Files imported:  {files_imported}")
    print(f"Files skipped:   {files_skipped}")
    print(f"Invalid files:   {invalid_files}")
    print(f"Records seen:    {records_seen}")
    print(f"Inserted rows:   {inserted}")
    print(f"Duplicates:      {duplicates}")
    print(f"Invalid rows:    {invalid_rows}")
    print(f"DB source rows:  {db_count}")
    print(f"Timestamp range: {time_range[0]} -> {time_range[1]}")
    print("===================================")


if __name__ == "__main__":
    main()
