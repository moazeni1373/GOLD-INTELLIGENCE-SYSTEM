from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path


@dataclass(frozen=True, slots=True)
class PlannedDay:
    trading_date: str
    status: str
    existing_records: int = 0
    estimated_records: int = 0
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class BatchWindow:
    start_date: str
    end_date: str
    day_count: int


@dataclass(frozen=True, slots=True)
class BackfillPlan:
    provider: str
    symbol: str
    timeframe: str
    start_date: str
    end_date: str
    total_calendar_days: int
    valid_archive_days: int
    missing_days: int
    invalid_archive_days: int
    estimated_api_requests: int
    estimated_records: int
    estimate_basis: str
    max_days_per_batch: int
    batches: tuple[BatchWindow, ...]
    days: tuple[PlannedDay, ...]

    def to_dict(self) -> dict:
        return asdict(self)


class AlgoSpecialBackfillPlanner:
    """Read-only historical backfill planner. Never calls the provider API."""

    def __init__(
        self,
        archive_root: str | Path = "data/raw/algospecial",
        max_days_per_batch: int = 31,
    ) -> None:
        if max_days_per_batch < 1:
            raise ValueError("max_days_per_batch must be at least 1")

        self.archive_root = Path(archive_root).resolve()
        self.max_days_per_batch = max_days_per_batch

    @staticmethod
    def _dates(start: date, end: date):
        current = start
        while current <= end:
            yield current
            current += timedelta(days=1)

    @staticmethod
    def _read_json(path: Path):
        with path.open("r", encoding="utf-8-sig") as file:
            return json.load(file)

    def _valid_archive(
        self,
        trading_day: date,
        symbol: str,
        timeframe: str,
    ) -> tuple[bool, int, str | None]:
        directory = (
            self.archive_root
            / symbol.lower()
            / timeframe.lower()
            / trading_day.strftime("%Y")
            / trading_day.strftime("%m")
            / trading_day.strftime("%d")
        )

        manifests = sorted(directory.glob("*.manifest.json"))

        for manifest_path in manifests:
            try:
                manifest = self._read_json(manifest_path)

                if not isinstance(manifest, dict):
                    continue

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
                raw_path = raw_path.resolve()

                try:
                    raw_path.relative_to(self.archive_root)
                except ValueError:
                    continue

                expected_raw = manifest_path.with_name(
                    manifest_path.name.removesuffix(".manifest.json") + ".json"
                ).resolve()

                if raw_path != expected_raw or not raw_path.is_file():
                    continue

                quality_path = manifest_path.with_name(
                    manifest_path.name.replace(
                        ".manifest.json", ".quality.json"
                    )
                )
                if not quality_path.is_file():
                    continue

                actual_hash = hashlib.sha256(raw_path.read_bytes()).hexdigest()
                if actual_hash != digest or raw_path.stem != digest:
                    continue

                payload = self._read_json(raw_path)
                rows = payload.get("data") if isinstance(payload, dict) else None

                if not isinstance(rows, list):
                    continue

                if len(rows) != manifest.get("received_rows"):
                    continue

                if len(rows) != manifest.get("provider_declared_rows"):
                    continue

                quality = self._read_json(quality_path)
                if not isinstance(quality, dict):
                    continue

                if (
                    quality.get("record_count") != len(rows)
                    or quality.get("timeframe") != timeframe
                ):
                    continue

                return True, len(rows), None

            except (OSError, ValueError, KeyError, TypeError):
                continue

        if manifests:
            return False, 0, "NO_VALID_MANIFEST_FOUND"

        return False, 0, "ARCHIVE_MISSING"

    @staticmethod
    def _make_batches(
        missing_dates: list[date],
        max_days: int,
    ) -> tuple[BatchWindow, ...]:
        if not missing_dates:
            return ()

        batches: list[BatchWindow] = []
        run_start = missing_dates[0]
        previous = missing_dates[0]
        run_count = 1

        def append_batch(start: date, count: int):
            offset = 0
            while offset < count:
                size = min(max_days, count - offset)
                batch_start = start + timedelta(days=offset)
                batch_end = batch_start + timedelta(days=size - 1)
                batches.append(
                    BatchWindow(
                        start_date=batch_start.isoformat(),
                        end_date=batch_end.isoformat(),
                        day_count=size,
                    )
                )
                offset += size

        for current in missing_dates[1:]:
            if current == previous + timedelta(days=1):
                run_count += 1
            else:
                append_batch(run_start, run_count)
                run_start = current
                run_count = 1
            previous = current

        append_batch(run_start, run_count)
        return tuple(batches)

    def plan(
        self,
        start_date: str,
        end_date: str,
        timeframe: str = "M1",
        symbol: str = "XAUUSD",
    ) -> BackfillPlan:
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

        if not self.archive_root.exists():
            raise FileNotFoundError(str(self.archive_root))

        days: list[PlannedDay] = []
        valid_counts: list[int] = []
        missing_dates: list[date] = []
        invalid_count = 0

        for current in self._dates(start, end):
            valid, count, reason = self._valid_archive(
                current, symbol, timeframe
            )

            if valid:
                days.append(
                    PlannedDay(
                        trading_date=current.isoformat(),
                        status="ARCHIVED_VALID",
                        existing_records=count,
                    )
                )
                valid_counts.append(count)
            else:
                missing_dates.append(current)
                if reason == "NO_VALID_MANIFEST_FOUND":
                    invalid_count += 1

                days.append(
                    PlannedDay(
                        trading_date=current.isoformat(),
                        status="NEEDS_DOWNLOAD",
                        reason=reason,
                    )
                )

        if valid_counts:
            average = sum(valid_counts) / len(valid_counts)
            estimated_per_day = round(average)
            estimate_basis = "AVERAGE_OF_VALID_ARCHIVED_DAYS"
        else:
            estimated_per_day = 1440 if timeframe == "M1" else 96
            estimate_basis = "THEORETICAL_CALENDAR_DAY_CEILING"

        estimated_total = estimated_per_day * len(missing_dates)

        updated_days = tuple(
            PlannedDay(
                trading_date=item.trading_date,
                status=item.status,
                existing_records=item.existing_records,
                estimated_records=(
                    estimated_per_day
                    if item.status == "NEEDS_DOWNLOAD"
                    else item.existing_records
                ),
                reason=item.reason,
            )
            for item in days
        )

        return BackfillPlan(
            provider="AlgoSpecial",
            symbol=symbol,
            timeframe=timeframe,
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            total_calendar_days=(end - start).days + 1,
            valid_archive_days=len(valid_counts),
            missing_days=len(missing_dates),
            invalid_archive_days=invalid_count,
            estimated_api_requests=len(missing_dates),
            estimated_records=estimated_total,
            estimate_basis=estimate_basis,
            max_days_per_batch=self.max_days_per_batch,
            batches=self._make_batches(
                missing_dates,
                self.max_days_per_batch,
            ),
            days=updated_days,
        )


def format_backfill_plan(plan: BackfillPlan) -> str:
    lines = [
        "ALGOSPECIAL HISTORICAL BACKFILL PLAN",
        "=" * 48,
        f"Symbol                : {plan.symbol}",
        f"Timeframe             : {plan.timeframe}",
        f"Date range            : {plan.start_date} -> {plan.end_date}",
        f"Calendar days         : {plan.total_calendar_days}",
        f"Valid archived days   : {plan.valid_archive_days}",
        f"Days needing download : {plan.missing_days}",
        f"Invalid archive days  : {plan.invalid_archive_days}",
        f"Estimated API requests: {plan.estimated_api_requests}",
        f"Estimated records     : {plan.estimated_records:,}",
        f"Estimate basis        : {plan.estimate_basis}",
        f"Batch limit           : {plan.max_days_per_batch} days",
        f"Planned batches       : {len(plan.batches)}",
        "",
        "BATCH WINDOWS",
        "-" * 48,
    ]

    for index, batch in enumerate(plan.batches, start=1):
        lines.append(
            f"{index:03d}. {batch.start_date} -> "
            f"{batch.end_date} ({batch.day_count} days)"
        )

    lines.extend([
        "",
        "No network requests were made.",
        "No files were downloaded or modified.",
        "Calendar dates include weekends and provider non-trading days.",
        "Record estimates are planning estimates, not guaranteed row counts.",
    ])

    return "\n".join(lines)
