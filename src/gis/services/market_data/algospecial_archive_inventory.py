from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


@dataclass
class ArchiveDay:
    symbol: str
    timeframe: str
    requested_date: date
    record_count: int
    first_timestamp: datetime | None
    last_timestamp: datetime | None
    raw_file: str
    manifest_file: str
    issues: list[str] = field(default_factory=list)


@dataclass
class CoverageSummary:
    symbol: str
    timeframe: str
    archive_days: int
    total_records: int
    first_date: date | None
    last_date: date | None
    calendar_days_in_range: int
    missing_calendar_dates: list[date]
    first_timestamp: datetime | None
    last_timestamp: datetime | None


@dataclass
class ArchiveInventoryReport:
    archive_root: str
    scanned_manifests: int
    valid_days: int
    invalid_days: int
    total_records: int
    summaries: list[CoverageSummary]
    days: list[ArchiveDay]
    issues: list[str]

    @property
    def is_valid(self) -> bool:
        return self.invalid_days == 0 and not self.issues


class AlgoSpecialArchiveInventory:
    """
    Read-only archive inventory.
    Provider timestamps remain naive and are never converted to UTC.
    """

    def __init__(
        self,
        archive_root: str | Path,
        project_root: str | Path | None = None,
    ) -> None:
        self.archive_root = Path(archive_root).resolve()

        # In normal project usage the archive root is:
        # <project>/data/raw/algospecial
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else self.archive_root.parent.parent.parent.resolve()
        )

    @staticmethod
    def _read_json(path: Path) -> Any:
        with path.open("r", encoding="utf-8-sig") as file:
            return json.load(file)

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime:
        if not isinstance(value, str):
            raise ValueError("Timestamp must be a string.")

        return datetime.strptime(value, "%Y.%m.%d %H:%M:%S")

    @staticmethod
    def _inside(path: Path, parent: Path) -> bool:
        try:
            path.resolve().relative_to(parent.resolve())
            return True
        except ValueError:
            return False

    def _resolve_raw_path(self, value: str) -> Path:
        normalized = value.replace("\\", "/")
        candidate = Path(normalized)

        if not candidate.is_absolute():
            candidate = self.project_root / candidate

        return candidate.resolve()

    def _inspect_manifest(
        self,
        manifest_path: Path,
    ) -> ArchiveDay:

        issues: list[str] = []
        manifest = self._read_json(manifest_path)

        if not isinstance(manifest, dict):
            raise ValueError("Manifest root must be a JSON object.")

        symbol = str(manifest.get("symbol") or "UNKNOWN").upper()
        timeframe = str(manifest.get("timeframe") or "UNKNOWN").upper()

        requested_date = date.fromisoformat(
            str(manifest["requested_date"])
        )

        raw_stem = manifest_path.name.removesuffix(
            ".manifest.json"
        )

        expected_raw = manifest_path.with_name(raw_stem + ".json")
        quality_path = manifest_path.with_name(
            raw_stem + ".quality.json"
        )

        declared_raw = manifest.get("raw_file")

        if not isinstance(declared_raw, str) or not declared_raw.strip():
            issues.append("RAW_PATH_MISSING")
        else:
            try:
                declared_path = self._resolve_raw_path(declared_raw)

                if not self._inside(
                    declared_path,
                    self.archive_root,
                ):
                    issues.append("RAW_PATH_OUTSIDE_ARCHIVE")
                elif declared_path != expected_raw.resolve():
                    issues.append("RAW_PATH_MISMATCH")
            except Exception:
                issues.append("RAW_PATH_INVALID")

        records: list = []

        if not expected_raw.is_file():
            issues.append("RAW_FILE_MISSING")
        else:
            try:
                payload = self._read_json(expected_raw)

                if not isinstance(payload, dict):
                    raise ValueError("Raw JSON root is not an object.")

                records = payload.get("data")

                if not isinstance(records, list):
                    raise ValueError("Raw JSON data is not a list.")

            except Exception as exc:
                records = []
                issues.append(f"RAW_READ_ERROR: {exc}")

        if len(records) != manifest.get("received_rows"):
            issues.append("RECORD_COUNT_MISMATCH")

        timestamps: list[datetime] = []

        for index, record in enumerate(records):
            try:
                if not isinstance(record, dict):
                    raise ValueError("Record is not an object.")

                timestamps.append(
                    self._parse_timestamp(record.get("Timestamp"))
                )
            except Exception as exc:
                issues.append(
                    f"INVALID_TIMESTAMP_RECORD_{index}: {exc}"
                )

        first_timestamp = min(timestamps) if timestamps else None
        last_timestamp = max(timestamps) if timestamps else None

        if not quality_path.is_file():
            issues.append("QUALITY_FILE_MISSING")
        else:
            try:
                quality = self._read_json(quality_path)

                if not isinstance(quality, dict):
                    issues.append("QUALITY_INVALID")
                else:
                    if quality.get("record_count") != len(records):
                        issues.append("QUALITY_COUNT_MISMATCH")

                    if quality.get("timeframe") != timeframe:
                        issues.append("QUALITY_TIMEFRAME_MISMATCH")

            except Exception as exc:
                issues.append(f"QUALITY_READ_ERROR: {exc}")

        if manifest.get("provider") != "AlgoSpecial":
            issues.append("PROVIDER_MISMATCH")

        return ArchiveDay(
            symbol=symbol,
            timeframe=timeframe,
            requested_date=requested_date,
            record_count=len(records),
            first_timestamp=first_timestamp,
            last_timestamp=last_timestamp,
            raw_file=str(expected_raw),
            manifest_file=str(manifest_path),
            issues=issues,
        )

    @staticmethod
    def _build_summary(
        symbol: str,
        timeframe: str,
        days: list[ArchiveDay],
    ) -> CoverageSummary:

        valid_days = [
            item for item in days if not item.issues
        ]

        dates = sorted({
            item.requested_date for item in valid_days
        })

        if not dates:
            return CoverageSummary(
                symbol=symbol,
                timeframe=timeframe,
                archive_days=0,
                total_records=0,
                first_date=None,
                last_date=None,
                calendar_days_in_range=0,
                missing_calendar_dates=[],
                first_timestamp=None,
                last_timestamp=None,
            )

        first_date = dates[0]
        last_date = dates[-1]

        calendar_dates = {
            first_date + timedelta(days=offset)
            for offset in range(
                (last_date - first_date).days + 1
            )
        }

        missing_dates = sorted(calendar_dates - set(dates))

        timestamps = [
            timestamp
            for item in valid_days
            for timestamp in (
                item.first_timestamp,
                item.last_timestamp,
            )
            if timestamp is not None
        ]

        return CoverageSummary(
            symbol=symbol,
            timeframe=timeframe,
            archive_days=len(dates),
            total_records=sum(
                item.record_count for item in valid_days
            ),
            first_date=first_date,
            last_date=last_date,
            calendar_days_in_range=len(calendar_dates),
            missing_calendar_dates=missing_dates,
            first_timestamp=min(timestamps) if timestamps else None,
            last_timestamp=max(timestamps) if timestamps else None,
        )

    def audit(self) -> ArchiveInventoryReport:
        if not self.archive_root.exists():
            raise FileNotFoundError(str(self.archive_root))

        if not self.archive_root.is_dir():
            raise NotADirectoryError(str(self.archive_root))

        manifests = sorted(
            self.archive_root.rglob("*.manifest.json"),
            key=lambda path: str(path).lower(),
        )

        days: list[ArchiveDay] = []
        global_issues: list[str] = []

        for manifest_path in manifests:
            try:
                days.append(
                    self._inspect_manifest(manifest_path)
                )
            except Exception as exc:
                global_issues.append(
                    f"{manifest_path}: {exc}"
                )

        grouped: dict[
            tuple[str, str], list[ArchiveDay]
        ] = defaultdict(list)

        for item in days:
            grouped[(item.symbol, item.timeframe)].append(item)

        summaries = [
            self._build_summary(symbol, timeframe, group)
            for (symbol, timeframe), group in sorted(
                grouped.items()
            )
        ]

        valid_days = sum(
            not item.issues for item in days
        )

        return ArchiveInventoryReport(
            archive_root=str(self.archive_root),
            scanned_manifests=len(manifests),
            valid_days=valid_days,
            invalid_days=len(days) - valid_days,
            total_records=sum(
                item.record_count
                for item in days
                if not item.issues
            ),
            summaries=summaries,
            days=days,
            issues=global_issues,
        )


def format_inventory_report(
    report: ArchiveInventoryReport,
) -> str:

    lines = [
        "ALGOSPECIAL ARCHIVE INVENTORY",
        "=" * 48,
        f"Archive root        : {report.archive_root}",
        f"Manifests scanned   : {report.scanned_manifests}",
        f"Valid archive days  : {report.valid_days}",
        f"Invalid archive days: {report.invalid_days}",
        f"Valid records       : {report.total_records}",
        "",
        "COVERAGE BY SYMBOL / TIMEFRAME",
        "-" * 48,
    ]

    for item in report.summaries:
        lines.extend([
            f"Symbol              : {item.symbol}",
            f"Timeframe           : {item.timeframe}",
            f"Archive days        : {item.archive_days}",
            f"Total records       : {item.total_records}",
            f"First archive date  : {item.first_date}",
            f"Last archive date   : {item.last_date}",
            f"Calendar days range : {item.calendar_days_in_range}",
            f"Missing calendar dates: {len(item.missing_calendar_dates)}",
            f"First provider timestamp: {item.first_timestamp}",
            f"Last provider timestamp : {item.last_timestamp}",
        ])

        if item.missing_calendar_dates:
            lines.append(
                "Missing dates: "
                + ", ".join(
                    value.isoformat()
                    for value in item.missing_calendar_dates
                )
            )

        lines.append("")

    lines.append("DAILY ARCHIVE DETAILS")
    lines.append("-" * 48)

    for item in report.days:
        status = "VALID" if not item.issues else "INVALID"

        lines.append(
            f"[{status}] {item.symbol} {item.timeframe} "
            f"{item.requested_date} records={item.record_count}"
        )

        for issue in item.issues:
            lines.append(f"  - {issue}")

    for issue in report.issues:
        lines.append(f"ERROR: {issue}")

    lines.extend([
        "",
        "NOTE:",
        "Missing dates are calendar-date gaps, not confirmed",
        "trading-session gaps. Provider timestamps are not UTC-converted.",
    ])

    return "\n".join(lines)
