from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

from gis.services.market_data.algospecial_downloader import (
    AlgoSpecialDownloader,
    NoDataAvailableError,
)


@dataclass(frozen=True, slots=True)
class BatchDayResult:
    trading_date: str
    status: str
    record_count: int = 0
    sha256: str | None = None
    raw_file: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class BatchResult:
    symbol: str
    timeframe: str
    start_date: str
    end_date: str
    total_days: int
    downloaded_days: int
    skipped_days: int
    failed_days: int
    no_data_days: int
    report_file: str
    days: tuple[BatchDayResult, ...]


class AlgoSpecialBatchDownloader:
    def __init__(
        self,
        archive_root: str | Path = "data/raw/algospecial",
        timeout: int = 60,
        retries: int = 2,
        request_delay_seconds: float = 2.0,
        max_days_per_run: int = 31,
    ) -> None:
        if request_delay_seconds < 0:
            raise ValueError("request_delay_seconds cannot be negative")

        if max_days_per_run < 1:
            raise ValueError("max_days_per_run must be at least 1")

        self.archive_root = Path(archive_root)
        self.request_delay_seconds = request_delay_seconds
        self.max_days_per_run = max_days_per_run

        self.downloader = AlgoSpecialDownloader(
            archive_root=self.archive_root,
            timeout=timeout,
            retries=retries,
        )

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")

        try:
            temporary.write_bytes(content)
            temporary.replace(path)
        finally:
            if temporary.exists():
                temporary.unlink()

    @staticmethod
    def _date_range(start: date, end: date):
        current = start
        while current <= end:
            yield current
            current += timedelta(days=1)

    def _archive_is_valid(
        self,
        trading_day: date,
        symbol: str,
        timeframe: str,
    ) -> dict | None:
        directory = (
            self.archive_root
            / symbol.lower()
            / timeframe.lower()
            / trading_day.strftime("%Y")
            / trading_day.strftime("%m")
            / trading_day.strftime("%d")
        )

        manifests = list(directory.glob("*.manifest.json"))

        for manifest_path in manifests:
            try:
                manifest = json.loads(
                    manifest_path.read_text(encoding="utf-8")
                )

                if (
                    manifest.get("provider") != "AlgoSpecial"
                    or manifest.get("symbol") != symbol
                    or manifest.get("timeframe") != timeframe
                    or manifest.get("requested_date") != trading_day.isoformat()
                ):
                    continue

                digest = manifest.get("sha256")
                if not isinstance(digest, str) or len(digest) != 64:
                    continue

                raw_path = Path(manifest["raw_file"])
                if not raw_path.is_absolute():
                    raw_path = Path.cwd() / raw_path

                quality_path = manifest_path.with_name(
                    manifest_path.name.replace(
                        ".manifest.json",
                        ".quality.json",
                    )
                )

                if not raw_path.is_file() or not quality_path.is_file():
                    continue

                actual_digest = hashlib.sha256(
                    raw_path.read_bytes()
                ).hexdigest()

                if actual_digest != digest:
                    continue

                payload = json.loads(raw_path.read_text(encoding="utf-8"))
                rows = payload.get("data")

                if not isinstance(rows, list):
                    continue

                if len(rows) != manifest.get("received_rows"):
                    continue

                return {
                    "record_count": len(rows),
                    "sha256": digest,
                    "raw_file": str(raw_path),
                }

            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                continue

        return None

    def _report_path(
        self,
        symbol: str,
        timeframe: str,
        start: date,
        end: date,
    ) -> Path:
        run_id = (
            f"{symbol.lower()}_{timeframe.lower()}_"
            f"{start.isoformat()}_{end.isoformat()}"
        )
        return self.archive_root / "_batch_runs" / f"{run_id}.json"

    def download_range(
        self,
        start_date: str,
        end_date: str,
        timeframe: str = "M1",
        symbol: str = "XAUUSD",
    ) -> BatchResult:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
        symbol = symbol.upper()
        timeframe = timeframe.upper()

        if end < start:
            raise ValueError("end_date must be on or after start_date")

        if symbol != "XAUUSD":
            raise ValueError("Only XAUUSD is currently supported")

        if timeframe not in {"M1", "M15"}:
            raise ValueError("Supported timeframes: M1, M15")

        total_days = (end - start).days + 1

        if total_days > self.max_days_per_run:
            raise ValueError(
                f"Range contains {total_days} days; "
                f"maximum per run is {self.max_days_per_run}"
            )

        report_path = self._report_path(
            symbol, timeframe, start, end
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)

        previous_results: dict[str, dict] = {}

        if report_path.exists():
            try:
                previous = json.loads(
                    report_path.read_text(encoding="utf-8")
                )
                for item in previous.get("days", []):
                    previous_results[item["trading_date"]] = item
            except (OSError, ValueError, KeyError, TypeError):
                previous_results = {}

        results: list[BatchDayResult] = []

        def save_progress() -> None:
            report = {
                "provider": "AlgoSpecial",
                "symbol": symbol,
                "timeframe": timeframe,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "total_days": total_days,
                "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                "resume_supported": True,
                "no_data_days": sum(item.status == "NO_DATA" for item in results),
                "failed_days": sum(item.status == "FAILED" for item in results),
                "days": [asdict(item) for item in results],
            }
            self._atomic_write(
                report_path,
                json.dumps(
                    report,
                    indent=2,
                    ensure_ascii=False,
                ).encode("utf-8"),
            )

        for trading_day in self._date_range(start, end):
            day_text = trading_day.isoformat()

            archived = self._archive_is_valid(
                trading_day,
                symbol,
                timeframe,
            )

            if archived is not None:
                result = BatchDayResult(
                    trading_date=day_text,
                    status="SKIPPED_VALID_ARCHIVE",
                    record_count=archived["record_count"],
                    sha256=archived["sha256"],
                    raw_file=archived["raw_file"],
                )
                results.append(result)
                save_progress()
                continue

            try:
                downloaded = self.downloader.download_day(
                    trading_date=day_text,
                    timeframe=timeframe,
                    symbol=symbol,
                )

                result = BatchDayResult(
                    trading_date=day_text,
                    status="DOWNLOADED",
                    record_count=downloaded.record_count,
                    sha256=downloaded.sha256,
                    raw_file=downloaded.raw_file,
                )

            except NoDataAvailableError as exc:
                result = BatchDayResult(
                    trading_date=day_text,
                    status="NO_DATA",
                    error=str(exc),
                )
            except Exception as exc:
                result = BatchDayResult(
                    trading_date=day_text,
                    status="FAILED",
                    error=f"{type(exc).__name__}: {exc}",
                )

            results.append(result)
            save_progress()

            if self.request_delay_seconds > 0:
                time.sleep(self.request_delay_seconds)

        downloaded_count = sum(
            item.status == "DOWNLOADED" for item in results
        )
        skipped_count = sum(
            item.status == "SKIPPED_VALID_ARCHIVE" for item in results
        )
        failed_count = sum(
            item.status == "FAILED" for item in results
        )
        no_data_count = sum(
            item.status == "NO_DATA" for item in results
        )

        return BatchResult(
            symbol=symbol,
            timeframe=timeframe,
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            total_days=total_days,
            downloaded_days=downloaded_count,
            skipped_days=skipped_count,
            failed_days=failed_count,
            no_data_days=no_data_count,
            report_file=str(report_path),
            days=tuple(results),
        )
