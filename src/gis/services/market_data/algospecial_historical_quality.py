from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return round(ordered[low], 6)
    result = ordered[low] * (high - position) + ordered[high] * (position - low)
    return round(result, 6)


def distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": round(min(values), 6),
        "max": round(max(values), 6),
        "mean": round(statistics.fmean(values), 6),
        "median": percentile(values, 0.5),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
    }


class AlgoSpecialHistoricalQualityAnalyzer:
    """Independent content-level quality analysis. Read-only."""

    def __init__(self, archive_root: str | Path, timeframe: str = "M1"):
        self.archive_root = Path(archive_root).resolve()
        self.timeframe = timeframe.upper()
        durations = {"M1": 60, "M15": 900}
        if self.timeframe not in durations:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        self.interval = timedelta(seconds=durations[self.timeframe])

    @staticmethod
    def _number(value: Any, field: str) -> float:
        if isinstance(value, bool):
            raise ValueError(f"{field} is boolean")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"{field} is not finite")
        return number

    @staticmethod
    def _timestamp(value: Any) -> datetime:
        if not isinstance(value, str):
            raise ValueError("Timestamp is not a string")
        return datetime.strptime(value, "%Y.%m.%d %H:%M:%S")

    def analyze(self) -> dict[str, Any]:
        if not self.archive_root.is_dir():
            raise FileNotFoundError(self.archive_root)

        raw_files = sorted(
            p for p in self.archive_root.rglob("*.json")
            if not p.name.endswith((".manifest.json", ".quality.json"))
            and "_batch_runs" not in p.parts
        )

        totals = Counter()
        issues = Counter()
        ranges: list[float] = []
        bodies: list[float] = []
        spreads: list[float] = []
        volumes: list[float] = []
        daily: dict[str, Counter] = defaultdict(Counter)
        first_timestamp = None
        last_timestamp = None
        previous_timestamp = None
        seen_timestamps: set[datetime] = set()
        gap_seconds: list[int] = []
        daily_first: dict[str, str] = {}
        daily_last: dict[str, str] = {}
        file_errors = []

        for path in raw_files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
                records = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(records, list):
                    raise ValueError("JSON does not contain a data list")
            except Exception as exc:
                totals["unreadable_files"] += 1
                file_errors.append({"file": str(path), "error": str(exc)})
                continue

            totals["files_read"] += 1
            file_previous = None

            for index, row in enumerate(records):
                totals["records_seen"] += 1
                if not isinstance(row, dict):
                    totals["invalid_records"] += 1
                    issues["INVALID_RECORD_SHAPE"] += 1
                    continue

                try:
                    ts = self._timestamp(row.get("Timestamp"))
                    o = self._number(row.get("Open"), "Open")
                    h = self._number(row.get("High"), "High")
                    low = self._number(row.get("Low"), "Low")
                    c = self._number(row.get("Close"), "Close")
                    volume = self._number(row.get("TickVolume"), "TickVolume")
                    spread = self._number(row.get("Spread"), "Spread")
                except (ValueError, TypeError, OverflowError) as exc:
                    totals["invalid_records"] += 1
                    issues["PARSE_OR_NONFINITE_ERROR"] += 1
                    continue

                day = ts.date().isoformat()
                daily[day]["records"] += 1

                if ts in seen_timestamps:
                    issues["DUPLICATE_TIMESTAMP"] += 1
                seen_timestamps.add(ts)

                if file_previous is not None:
                    delta = (ts - file_previous).total_seconds()
                    if delta <= 0:
                        issues["NON_INCREASING_FILE_TIMESTAMP"] += 1
                    elif delta > self.interval.total_seconds():
                        issues["TIME_GAP"] += 1
                        gap_seconds.append(int(delta))
                file_previous = ts

                if previous_timestamp is None or ts > previous_timestamp:
                    previous_timestamp = ts

                if first_timestamp is None or ts < first_timestamp:
                    first_timestamp = ts
                if last_timestamp is None or ts > last_timestamp:
                    last_timestamp = ts

                if day not in daily_first or ts.isoformat() < daily_first[day]:
                    daily_first[day] = ts.isoformat()
                if day not in daily_last or ts.isoformat() > daily_last[day]:
                    daily_last[day] = ts.isoformat()

                valid = True
                if min(o, h, low, c) <= 0:
                    issues["NONPOSITIVE_OHLC"] += 1
                    valid = False
                if h < max(o, c, low) or low > min(o, c, h):
                    issues["OHLC_SHAPE_VIOLATION"] += 1
                    valid = False
                if volume < 0:
                    issues["NEGATIVE_TICK_VOLUME"] += 1
                    valid = False
                if spread < 0:
                    issues["NEGATIVE_SPREAD"] += 1
                    valid = False

                if not valid:
                    totals["invalid_records"] += 1
                    daily[day]["invalid_records"] += 1
                    continue

                totals["valid_records"] += 1
                daily[day]["valid_records"] += 1

                candle_range = h - low
                candle_body = abs(c - o)
                ranges.append(candle_range)
                bodies.append(candle_body)
                spreads.append(spread)
                volumes.append(volume)

                if candle_range == 0:
                    issues["FLAT_CANDLE"] += 1
                    daily[day]["flat_candles"] += 1
                if volume == 0:
                    issues["ZERO_TICK_VOLUME"] += 1
                if spread == 0:
                    issues["ZERO_SPREAD"] += 1

        ordered_days = sorted(daily)
        day_summaries = []
        for day in ordered_days:
            values = daily[day]
            day_summaries.append({
                "date": day,
                **dict(values),
                "first_timestamp": daily_first.get(day),
                "last_timestamp": daily_last.get(day),
            })

        report = {
            "analyzer": "AlgoSpecialHistoricalQualityAnalyzer",
            "version": "1.0.0",
            "symbol": "XAUUSD",
            "timeframe": self.timeframe,
            "timestamp_basis": "BROKER_SERVER_TIME_UNRESOLVED",
            "price_basis": "UNKNOWN",
            "archive_root": str(self.archive_root),
            "files_read": totals["files_read"],
            "unreadable_files": totals["unreadable_files"],
            "records_seen": totals["records_seen"],
            "valid_records": totals["valid_records"],
            "invalid_records": totals["invalid_records"],
            "first_timestamp_raw": first_timestamp.isoformat() if first_timestamp else None,
            "last_timestamp_raw": last_timestamp.isoformat() if last_timestamp else None,
            "issue_counts": dict(sorted(issues.items())),
            "distributions": {
                "candle_range": distribution(ranges),
                "candle_body": distribution(bodies),
                "tick_volume": distribution(volumes),
                "spread_raw_broker_points": distribution(spreads),
            },
            "gap_seconds": distribution([float(x) for x in gap_seconds]),
            "daily": day_summaries,
            "file_errors": file_errors,
            "limitations": [
                "No timezone conversion was performed.",
                "Price basis remains unknown; OHLC values are not classified as BID, ASK or MID.",
                "Spread is retained in raw broker points; no price-unit conversion was performed.",
                "TickVolume is treated as tick count, not traded volume.",
                "Gap counts are measured within individual files; no market-session calendar is applied.",
            ],
        }
        report["quality_status"] = (
            "PASS"
            if report["unreadable_files"] == 0
            and report["invalid_records"] == 0
            and issues["DUPLICATE_TIMESTAMP"] == 0
            and issues["NON_INCREASING_FILE_TIMESTAMP"] == 0
            else "REVIEW_REQUIRED"
        )
        return report


def write_reports(report: dict[str, Any], output_dir: str | Path) -> tuple[Path, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    json_path = output / "algospecial_m1_independent_quality.json"
    md_path = output / "algospecial_m1_independent_quality.md"

    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    lines = [
        "# AlgoSpecial Historical Data Quality Report",
        "",
        f"- Status: **{report['quality_status']}**",
        f"- Symbol: {report['symbol']}",
        f"- Timeframe: {report['timeframe']}",
        f"- Files read: {report['files_read']}",
        f"- Records seen: {report['records_seen']}",
        f"- Valid records: {report['valid_records']}",
        f"- Invalid records: {report['invalid_records']}",
        f"- Unreadable files: {report['unreadable_files']}",
        f"- First timestamp (raw): {report['first_timestamp_raw']}",
        f"- Last timestamp (raw): {report['last_timestamp_raw']}",
        "",
        "## Issue counts",
    ]
    for key, value in report["issue_counts"].items():
        lines.append(f"- {key}: {value}")

    lines.extend(["", "## Distributions"])
    for name, stats in report["distributions"].items():
        lines.append(f"### {name}")
        for key, value in stats.items():
            lines.append(f"- {key}: {value}")

    lines.extend(["", "## Limitations"])
    lines.extend(f"- {item}" for item in report["limitations"])

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path
