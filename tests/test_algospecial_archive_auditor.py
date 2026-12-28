import hashlib
import json
from pathlib import Path

import pytest

from gis.services.market_data.algospecial_archive_auditor import (
    AlgoSpecialArchiveAuditor,
)


def create_archive(tmp_path: Path):
    project_root = tmp_path
    archive_root = (
        project_root / "data" / "raw" / "algospecial"
    )

    day_dir = (
        archive_root / "xauusd" / "m1" / "2026" / "10" / "30"
    )
    day_dir.mkdir(parents=True)

    records = [
        {
            "Timestamp": "2026.10.30 20:33:00",
            "Open": 3878.541,
            "High": 3878.77,
            "Low": 3877.026,
            "Close": 3877.026,
            "TickVolume": 149,
            "Spread": 240,
        }
    ]

    raw_bytes = json.dumps(
        {"data": records},
        separators=(",", ":"),
    ).encode("utf-8")

    digest = hashlib.sha256(raw_bytes).hexdigest()

    raw_path = day_dir / f"{digest}.json"
    manifest_path = day_dir / f"{digest}.manifest.json"
    quality_path = day_dir / f"{digest}.quality.json"

    raw_path.write_bytes(raw_bytes)

    manifest = {
        "provider": "AlgoSpecial",
        "symbol": "XAUUSD",
        "timeframe": "M1",
        "requested_date": "2026-10-30",
        "provider_timestamp_timezone": "UNRESOLVED",
        "received_rows": len(records),
        "provider_declared_rows": len(records),
        "sha256": digest,
        "raw_file": str(raw_path.relative_to(project_root)),
        "timestamp_conversion_performed": False,
    }

    manifest_path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    quality = {
        "timeframe": "M1",
        "record_count": len(records),
        "duplicate_count": 0,
        "out_of_order_count": 0,
        "invalid_ohlc_count": 0,
        "timestamp_conversion_performed": False,
    }

    quality_path.write_text(
        json.dumps(quality),
        encoding="utf-8",
    )

    return (
        project_root,
        archive_root,
        raw_path,
        manifest_path,
        quality_path,
    )


def test_valid_archive_passes(tmp_path):
    project_root, archive_root, *_ = create_archive(tmp_path)

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert report.is_valid
    assert report.scanned_manifests == 1
    assert report.valid_archives == 1
    assert report.invalid_archives == 0
    assert report.orphan_raw_files == 0


def test_detects_raw_file_hash_corruption(tmp_path):
    project_root, archive_root, raw_path, *_ = create_archive(tmp_path)
    raw_path.write_text('{"data":[]}', encoding="utf-8")

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "SHA256_MISMATCH" in {
        issue.code for issue in report.issues
    }


def test_detects_missing_raw_file(tmp_path):
    project_root, archive_root, raw_path, *_ = create_archive(tmp_path)
    raw_path.unlink()

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "RAW_FILE_MISSING" in {
        issue.code for issue in report.issues
    }


def test_detects_missing_quality_file(tmp_path):
    project_root, archive_root, _, _, quality_path = create_archive(tmp_path)
    quality_path.unlink()

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "QUALITY_FILE_MISSING" in {
        issue.code for issue in report.issues
    }


def test_detects_record_count_mismatch(tmp_path):
    project_root, archive_root, _, manifest_path, _ = create_archive(tmp_path)

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )
    manifest["received_rows"] = 99

    manifest_path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "RECORD_COUNT_MISMATCH" in {
        issue.code for issue in report.issues
    }


def test_detects_quality_count_mismatch(tmp_path):
    project_root, archive_root, _, _, quality_path = create_archive(tmp_path)

    quality = json.loads(
        quality_path.read_text(encoding="utf-8")
    )
    quality["record_count"] = 999

    quality_path.write_text(
        json.dumps(quality),
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "QUALITY_COUNT_MISMATCH" in {
        issue.code for issue in report.issues
    }


def test_detects_orphan_raw_file(tmp_path):
    project_root, archive_root, *_ = create_archive(tmp_path)

    orphan_dir = (
        archive_root / "xauusd" / "m1" / "2026" / "10" / "31"
    )
    orphan_dir.mkdir(parents=True)

    (orphan_dir / ("a" * 64 + ".json")).write_text(
        '{"data":[]}',
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert report.orphan_raw_files == 1
    assert "ORPHAN_RAW_FILE" in {
        issue.code for issue in report.issues
    }


def test_detects_invalid_manifest_json(tmp_path):
    project_root, archive_root, _, manifest_path, _ = create_archive(tmp_path)

    manifest_path.write_text(
        "{invalid json",
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "MANIFEST_READ_ERROR" in {
        issue.code for issue in report.issues
    }


def test_rejects_declared_raw_path_outside_archive(tmp_path):
    project_root, archive_root, _, manifest_path, _ = create_archive(tmp_path)

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    manifest["raw_file"] = str(
        project_root / "outside.json"
    )

    manifest_path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert "RAW_PATH_OUTSIDE_ARCHIVE" in {
        issue.code for issue in report.issues
    }


def test_empty_archive_is_valid(tmp_path):
    archive_root = tmp_path / "empty"
    archive_root.mkdir()

    report = AlgoSpecialArchiveAuditor(
        archive_root, tmp_path
    ).audit()

    assert report.is_valid
    assert report.scanned_manifests == 0


def test_missing_archive_root_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        AlgoSpecialArchiveAuditor(
            tmp_path / "missing", tmp_path
        ).audit()


def test_batch_report_is_not_counted_as_orphan(tmp_path):
    project_root, archive_root, *_ = create_archive(tmp_path)

    batch_dir = archive_root / "_batch_runs"
    batch_dir.mkdir()

    (batch_dir / "xauusd_m1_test.json").write_text(
        '{"days":[]}',
        encoding="utf-8",
    )

    report = AlgoSpecialArchiveAuditor(
        archive_root, project_root
    ).audit()

    assert report.is_valid
    assert report.orphan_raw_files == 0
