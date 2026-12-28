from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from gis.services.market_data.algospecial_adapter import (
    API_URL,
    AlgoSpecialCandle,
    _parse_candle,
)


class NoDataAvailableError(ValueError):
    """Provider returned no records for the requested date."""


@dataclass(frozen=True, slots=True)
class ArchiveResult:
    symbol: str
    timeframe: str
    trading_date: str
    record_count: int
    sha256: str
    raw_file: str
    manifest_file: str
    quality_report_file: str
    duplicate_count: int
    out_of_order_count: int
    invalid_ohlc_count: int
    gap_count: int
    missing_intervals_estimate: int


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")

    try:
        temporary.write_bytes(content)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _quality_report(
    records: list[AlgoSpecialCandle],
    timeframe: str,
) -> dict:
    interval_seconds = {
        "M1": 60,
        "M15": 900,
    }[timeframe]

    duplicates = 0
    out_of_order = 0
    invalid_ohlc = 0
    gaps = 0
    missing_intervals = 0

    seen = set()
    previous = None

    for candle in records:
        timestamp = candle.timestamp_naive

        if timestamp in seen:
            duplicates += 1
        seen.add(timestamp)

        if previous is not None:
            delta = int((timestamp - previous).total_seconds())

            if delta < 0:
                out_of_order += 1
            elif delta > interval_seconds:
                gaps += 1
                missing_intervals += max(
                    0,
                    delta // interval_seconds - 1,
                )

        previous = timestamp

        if (
            candle.high_price < max(
                candle.open_price,
                candle.close_price,
                candle.low_price,
            )
            or candle.low_price > min(
                candle.open_price,
                candle.close_price,
                candle.high_price,
            )
        ):
            invalid_ohlc += 1

    return {
        "timeframe": timeframe,
        "record_count": len(records),
        "duplicate_count": duplicates,
        "out_of_order_count": out_of_order,
        "invalid_ohlc_count": invalid_ohlc,
        "gap_count": gaps,
        "missing_intervals_estimate": missing_intervals,
        "timestamp_timezone": "UNRESOLVED_PROVIDER_SERVER_TIME",
        "timestamp_conversion_performed": False,
        "tick_volume_semantics": "TICK_VOLUME",
        "spread_unit": "UNRESOLVED_BROKER_POINTS",
        "gaps_are_observations_not_automatic_rejections": True,
    }


class AlgoSpecialDownloader:
    def __init__(
        self,
        archive_root: str | Path = "data/raw/algospecial",
        timeout: int = 60,
        retries: int = 2,
    ) -> None:
        self.archive_root = Path(archive_root)
        self.timeout = timeout
        self.retries = retries

    def download_day(
        self,
        trading_date: str,
        timeframe: str = "M1",
        symbol: str = "XAUUSD",
    ) -> ArchiveResult:
        day = date.fromisoformat(trading_date)
        symbol = symbol.upper()
        timeframe = timeframe.upper()

        if symbol != "XAUUSD":
            raise ValueError("Only XAUUSD is currently supported")

        if timeframe not in {"M1", "M15"}:
            raise ValueError("Supported timeframes: M1, M15")

        params = {
            "symbol": symbol,
            "tf": timeframe,
            "from": day.isoformat(),
            "to": day.isoformat(),
            "format": "json",
        }

        request = Request(
            f"{API_URL}?{urlencode(params)}",
            headers={"User-Agent": "Gold-Intelligence-System/1.0"},
            method="GET",
        )

        raw_bytes = None
        last_error = None

        for attempt in range(self.retries + 1):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    raw_bytes = response.read()
                break

            except HTTPError as exc:
                last_error = exc
                if exc.code == 429 or 500 <= exc.code < 600:
                    if attempt < self.retries:
                        time.sleep(2 ** attempt)
                        continue
                raise

            except URLError as exc:
                last_error = exc
                if attempt < self.retries:
                    time.sleep(2 ** attempt)
                    continue
                raise

        if raw_bytes is None:
            raise RuntimeError("API request failed") from last_error

        payload = json.loads(raw_bytes.decode("utf-8"))

        if not isinstance(payload, dict):
            raise ValueError("Invalid API response: expected JSON object")

        if payload.get("symbol", symbol).upper() != symbol:
            raise ValueError("API returned an unexpected symbol")

        if payload.get("timeframe", timeframe).upper() != timeframe:
            raise ValueError("API returned an unexpected timeframe")

        rows = payload.get("data")

        if not isinstance(rows, list):
            raise ValueError("API response data must be a list")

        if not rows:
            raise NoDataAvailableError(
                f"No candle records available for {day.isoformat()}"
            )

        declared_rows = int(payload.get("rows", len(rows)))

        if declared_rows != len(rows):
            raise ValueError(
                f"Row count mismatch: declared={declared_rows}, "
                f"received={len(rows)}"
            )

        records = [_parse_candle(row) for row in rows]

        if any(
            record.timestamp_naive.date() != day
            for record in records
        ):
            raise ValueError("API returned records outside requested date")

        quality = _quality_report(records, timeframe)

        received_at = datetime.now(timezone.utc).isoformat()
        digest = hashlib.sha256(raw_bytes).hexdigest()

        directory = (
            self.archive_root
            / symbol.lower()
            / timeframe.lower()
            / day.strftime("%Y")
            / day.strftime("%m")
            / day.strftime("%d")
        )

        raw_file = directory / f"{digest}.json"
        manifest_file = directory / f"{digest}.manifest.json"
        quality_file = directory / f"{digest}.quality.json"

        if not raw_file.exists():
            _atomic_write(raw_file, raw_bytes)

        manifest = {
            "provider": "AlgoSpecial",
            "symbol": symbol,
            "timeframe": timeframe,
            "requested_date": day.isoformat(),
            "provider_timestamp_timezone": "UNRESOLVED",
            "received_at_utc": received_at,
            "provider_declared_rows": declared_rows,
            "received_rows": len(records),
            "sha256": digest,
            "raw_file": str(raw_file),
            "request_parameters": params,
            "timestamp_conversion_performed": False,
        }

        _atomic_write(
            manifest_file,
            json.dumps(
                manifest,
                indent=2,
                ensure_ascii=False,
            ).encode("utf-8"),
        )

        _atomic_write(
            quality_file,
            json.dumps(
                quality,
                indent=2,
                ensure_ascii=False,
            ).encode("utf-8"),
        )

        return ArchiveResult(
            symbol=symbol,
            timeframe=timeframe,
            trading_date=day.isoformat(),
            record_count=len(records),
            sha256=digest,
            raw_file=str(raw_file),
            manifest_file=str(manifest_file),
            quality_report_file=str(quality_file),
            duplicate_count=quality["duplicate_count"],
            out_of_order_count=quality["out_of_order_count"],
            invalid_ohlc_count=quality["invalid_ohlc_count"],
            gap_count=quality["gap_count"],
            missing_intervals_estimate=quality[
                "missing_intervals_estimate"
            ],
        )

