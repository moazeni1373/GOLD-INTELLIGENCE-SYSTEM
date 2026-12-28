import hashlib
import json
from pathlib import Path

from gis.services.market_data.algospecial_archive_inventory import (
    AlgoSpecialArchiveInventory,
)


def create_day(root: Path, day: str, records: list[dict]):
    archive_root = root / "data" / "raw" / "algospecial"

    year, month, day_number = day.split("-")

    folder = (
        archive_root / "xauusd" / "m1"
        / year / month / day_number
    )
    folder.mkdir(parents=True, exist_ok=True)

    raw_bytes = json.dumps(
        {"data": records},
        separators=(",", ":"),
    ).encode("utf-8")

    digest = hashlib.sha256(raw_bytes).hexdigest()

    raw_path = folder / f"{digest}.json"
    manifest_path = folder / f"{digest}.manifest.json"
    quality_path = folder / f"{digest}.quality.json"

    raw_path.write_bytes(raw_bytes)

    manifest = {
        "provider": "AlgoSpecial",
        "symbol": "XAUUSD",
        "timeframe": "M1",
        "requested_date": day,
        "received_rows": len(records),
        "provider_declared_rows": len(records),
        "sha256": digest,
        "raw_file": str(raw_path.relative_to(root)),
    }

    manifest_path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    quality = {
        "timeframe": "M1",
        "record_count": len(records),
    }

    quality_path.write_text(
        json.dumps(quality),
        encoding="utf-8",
    )

    return archive_root


def sample_record(timestamp: str):
    return {
        "Timestamp": timestamp,
        "Open": 100.0,
        "High": 101.0,
        "Low": 99.0,
        "Close": 100.5,
        "TickVolume": 100,
        "Spread": 240,
    }


def test_inventory_counts_valid_records(tmp_path):
    archive_root = create_day(
        tmp_path,
        "2026-10-29",
        [
            sample_record("2026.10.29 10:00:00"),
            sample_record("2026.10.29 10:01:00"),
        ],
    )

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    assert report.valid_days == 1
    assert report.invalid_days == 0
    assert report.total_records == 2


def test_inventory_detects_missing_calendar_date(tmp_path):
    archive_root = create_day(
        tmp_path,
        "2026-10-29",
        [sample_record("2026.10.29 10:00:00")],
    )

    create_day(
        tmp_path,
        "2026-10-31",
        [sample_record("2026.10.31 10:00:00")],
    )

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    summary = report.summaries[0]

    assert summary.archive_days == 2
    assert summary.calendar_days_in_range == 3
    assert summary.missing_calendar_dates == [
        __import__("datetime").date(2026, 10, 30)
    ]


def test_inventory_preserves_naive_provider_timestamps(tmp_path):
    archive_root = create_day(
        tmp_path,
        "2026-10-29",
        [sample_record("2026.10.29 10:00:00")],
    )

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    timestamp = report.summaries[0].first_timestamp

    assert timestamp is not None
    assert timestamp.tzinfo is None


def test_inventory_detects_invalid_timestamp(tmp_path):
    archive_root = create_day(
        tmp_path,
        "2026-10-29",
        [sample_record("invalid timestamp")],
    )

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    assert report.invalid_days == 1
    assert any(
        issue.startswith("INVALID_TIMESTAMP")
        for day in report.days
        for issue in day.issues
    )


def test_inventory_detects_quality_mismatch(tmp_path):
    archive_root = create_day(
        tmp_path,
        "2026-10-29",
        [sample_record("2026.10.29 10:00:00")],
    )

    quality_path = next(
        archive_root.rglob("*.quality.json")
    )

    quality = json.loads(
        quality_path.read_text(encoding="utf-8")
    )
    quality["record_count"] = 999

    quality_path.write_text(
        json.dumps(quality),
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    assert report.invalid_days == 1
    assert "QUALITY_COUNT_MISMATCH" in report.days[0].issues


def test_empty_archive_returns_empty_inventory(tmp_path):
    archive_root = tmp_path / "empty"
    archive_root.mkdir()

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    assert report.scanned_manifests == 0
    assert report.total_records == 0
    assert report.summaries == []


def test_inventory_separates_timeframes(tmp_path):
    archive_root = create_day(
        tmp_path,
        "2026-10-29",
        [sample_record("2026.10.29 10:00:00")],
    )

    m15_folder = (
        archive_root / "xauusd" / "m15"
        / "2026" / "10" / "29"
    )
    m15_folder.mkdir(parents=True)

    records = [sample_record("2026.10.29 10:00:00")]
    raw_bytes = json.dumps(
        {"data": records},
        separators=(",", ":"),
    ).encode("utf-8")

    digest = hashlib.sha256(raw_bytes).hexdigest()

    (m15_folder / f"{digest}.json").write_bytes(raw_bytes)

    (m15_folder / f"{digest}.manifest.json").write_text(
        json.dumps({
            "provider": "AlgoSpecial",
            "symbol": "XAUUSD",
            "timeframe": "M15",
            "requested_date": "2026-10-29",
            "received_rows": 1,
            "sha256": digest,
            "raw_file": str(
                (m15_folder / f"{digest}.json").relative_to(tmp_path)
            ),
        }),
        encoding="utf-8",
    )

    (m15_folder / f"{digest}.quality.json").write_text(
        json.dumps({
            "timeframe": "M15",
            "record_count": 1,
        }),
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveInventory(archive_root).audit()

    assert len(report.summaries) == 2
    assert {item.timeframe for item in report.summaries} == {
        "M1", "M15"
    }


def test_missing_archive_root_raises(tmp_path):
    import pytest

    with pytest.raises(FileNotFoundError):
        AlgoSpecialArchiveInventory(
            tmp_path / "missing"
        ).audit()
