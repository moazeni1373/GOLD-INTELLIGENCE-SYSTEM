import hashlib
import json

import pytest

from gis.services.market_data.algospecial_backfill_planner import (
    AlgoSpecialBackfillPlanner,
)


def create_archive(root, day, timeframe="M1", count=10):
    folder = (
        root / "xauusd" / timeframe.lower()
        / day[:4] / day[5:7] / day[8:10]
    )
    folder.mkdir(parents=True)

    rows = [
        {"Timestamp": f"{day.replace('-', '.') } 10:{i:02d}:00"}
        for i in range(count)
    ]
    raw = json.dumps(
        {"data": rows}, separators=(",", ":")
    ).encode()
    digest = hashlib.sha256(raw).hexdigest()

    raw_path = folder / f"{digest}.json"
    raw_path.write_bytes(raw)

    manifest = {
        "provider": "AlgoSpecial",
        "symbol": "XAUUSD",
        "timeframe": timeframe,
        "requested_date": day,
        "received_rows": count,
        "provider_declared_rows": count,
        "sha256": digest,
        "raw_file": str(raw_path),
    }
    (folder / f"{digest}.manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    (folder / f"{digest}.quality.json").write_text(
        json.dumps({"record_count": count, "timeframe": timeframe}),
        encoding="utf-8",
    )


def test_plan_marks_missing_days(tmp_path):
    root = tmp_path / "data" / "raw" / "algospecial"
    root.mkdir(parents=True)
    create_archive(root, "2026-10-29")

    plan = AlgoSpecialBackfillPlanner(root).plan(
        "2026-10-29", "2026-10-31"
    )

    assert plan.valid_archive_days == 1
    assert plan.missing_days == 2
    assert plan.estimated_api_requests == 2
    assert plan.days[0].status == "ARCHIVED_VALID"


def test_estimate_uses_valid_archive_average(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    create_archive(root, "2026-10-29", count=100)
    create_archive(root, "2026-10-30", count=200)

    plan = AlgoSpecialBackfillPlanner(root).plan(
        "2026-10-29", "2026-10-31"
    )

    assert plan.estimated_records == 150
    assert plan.estimate_basis == "AVERAGE_OF_VALID_ARCHIVED_DAYS"


def test_fallback_estimate_is_theoretical_ceiling(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()

    plan = AlgoSpecialBackfillPlanner(root).plan(
        "2026-10-29", "2026-10-30", timeframe="M15"
    )

    assert plan.estimated_records == 192
    assert plan.estimate_basis == "THEORETICAL_CALENDAR_DAY_CEILING"


def test_batches_respect_maximum_and_split_gaps(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    create_archive(root, "2026-10-02")

    plan = AlgoSpecialBackfillPlanner(
        root, max_days_per_batch=3
    ).plan("2026-10-01", "2026-10-08")

    assert all(batch.day_count <= 3 for batch in plan.batches)
    assert plan.batches[0].start_date == "2026-10-01"
    assert plan.batches[0].end_date == "2026-10-01"
    assert plan.batches[1].start_date == "2026-10-03"


def test_corrupt_hash_requires_redownload(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    create_archive(root, "2026-10-29")

    raw_file = next(root.rglob("*.json"))
    raw_file.write_text('{"data":[]}', encoding="utf-8")

    plan = AlgoSpecialBackfillPlanner(root).plan(
        "2026-10-29", "2026-10-29"
    )

    assert plan.missing_days == 1
    assert plan.invalid_archive_days == 1


def test_invalid_date_range_rejected(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()

    with pytest.raises(ValueError):
        AlgoSpecialBackfillPlanner(root).plan(
            "2026-10-30", "2026-10-29"
        )


def test_unsupported_timeframe_rejected(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()

    with pytest.raises(ValueError):
        AlgoSpecialBackfillPlanner(root).plan(
            "2026-10-29", "2026-10-29", timeframe="H1"
        )


def test_planner_does_not_change_archive(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    create_archive(root, "2026-10-29")
    before = sorted(
        (str(p.relative_to(root)), p.read_bytes())
        for p in root.rglob("*") if p.is_file()
    )

    AlgoSpecialBackfillPlanner(root).plan(
        "2026-10-29", "2026-10-31"
    )

    after = sorted(
        (str(p.relative_to(root)), p.read_bytes())
        for p in root.rglob("*") if p.is_file()
    )
    assert before == after
