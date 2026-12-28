import json
from types import SimpleNamespace

import pytest

import gis.services.market_data.algospecial_batch_downloader as batch_module
from gis.services.market_data.algospecial_batch_downloader import (
    AlgoSpecialBatchDownloader,
)


def make_downloader(tmp_path, **kwargs):
    return AlgoSpecialBatchDownloader(
        archive_root=tmp_path,
        request_delay_seconds=0,
        **kwargs,
    )


def fake_download(record_count=100, digest="a" * 64):
    return SimpleNamespace(
        record_count=record_count,
        sha256=digest,
        raw_file="fake/archive.json",
    )


def test_download_range_downloads_all_days(tmp_path, monkeypatch):
    batch = make_downloader(tmp_path)
    calls = []

    def fake_download_day(**kwargs):
        calls.append(kwargs)
        return fake_download()

    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        fake_download_day,
    )

    result = batch.download_range(
        "2026-10-27",
        "2026-10-29",
    )

    assert result.total_days == 3
    assert result.downloaded_days == 3
    assert result.skipped_days == 0
    assert result.failed_days == 0
    assert len(calls) == 3
    assert all(item.status == "DOWNLOADED" for item in result.days)


def test_valid_archives_are_skipped(tmp_path, monkeypatch):
    batch = make_downloader(tmp_path)

    monkeypatch.setattr(
        batch,
        "_archive_is_valid",
        lambda trading_day, symbol, timeframe: {
            "record_count": 120,
            "sha256": "b" * 64,
            "raw_file": "existing/archive.json",
        },
    )

    def unexpected_download(**kwargs):
        raise AssertionError("Valid archive must not be downloaded again.")

    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        unexpected_download,
    )

    result = batch.download_range(
        "2026-10-27",
        "2026-10-28",
    )

    assert result.downloaded_days == 0
    assert result.skipped_days == 2
    assert result.failed_days == 0
    assert all(
        item.status == "SKIPPED_VALID_ARCHIVE"
        for item in result.days
    )


def test_existing_archive_is_checked_per_day(tmp_path, monkeypatch):
    batch = make_downloader(tmp_path)
    downloaded_dates = []

    def archive_check(trading_day, symbol, timeframe):
        if trading_day.isoformat() == "2026-10-27":
            return {
                "record_count": 50,
                "sha256": "c" * 64,
                "raw_file": "existing.json",
            }
        return None

    def fake_download_day(**kwargs):
        downloaded_dates.append(kwargs["trading_date"])
        return fake_download()

    monkeypatch.setattr(batch, "_archive_is_valid", archive_check)
    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        fake_download_day,
    )

    result = batch.download_range(
        "2026-10-27",
        "2026-10-29",
    )

    assert result.skipped_days == 1
    assert result.downloaded_days == 2
    assert downloaded_dates == ["2026-10-28", "2026-10-29"]


def test_failed_day_does_not_stop_batch(tmp_path, monkeypatch):
    batch = make_downloader(tmp_path)
    calls = []

    def fake_download_day(**kwargs):
        day = kwargs["trading_date"]
        calls.append(day)

        if day == "2026-10-28":
            raise RuntimeError("Simulated provider failure")

        return fake_download()

    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        fake_download_day,
    )

    result = batch.download_range(
        "2026-10-27",
        "2026-10-29",
    )

    assert len(calls) == 3
    assert result.downloaded_days == 2
    assert result.failed_days == 1
    assert result.days[1].status == "FAILED"
    assert "Simulated provider failure" in result.days[1].error


def test_progress_report_is_saved_after_each_day(tmp_path, monkeypatch):
    batch = make_downloader(tmp_path)
    progress_snapshots = []

    original_write = batch._atomic_write

    def capture_write(path, content):
        if path.parent.name == "_batch_runs":
            progress_snapshots.append(json.loads(content.decode("utf-8")))
        original_write(path, content)

    monkeypatch.setattr(batch, "_atomic_write", capture_write)
    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        lambda **kwargs: fake_download(),
    )

    result = batch.download_range(
        "2026-10-27",
        "2026-10-29",
    )

    assert len(progress_snapshots) == 3
    assert [
        len(snapshot["days"]) for snapshot in progress_snapshots
    ] == [1, 2, 3]

    report = json.loads(
        __import__("pathlib").Path(result.report_file).read_text(
            encoding="utf-8"
        )
    )

    assert report["resume_supported"] is True
    assert report["total_days"] == 3
    assert len(report["days"]) == 3


def test_batch_request_delay_is_applied(tmp_path, monkeypatch):
    batch = AlgoSpecialBatchDownloader(
        archive_root=tmp_path,
        request_delay_seconds=1.5,
    )

    delays = []

    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        lambda **kwargs: fake_download(),
    )
    monkeypatch.setattr(
        batch_module.time,
        "sleep",
        lambda seconds: delays.append(seconds),
    )

    batch.download_range(
        "2026-10-27",
        "2026-10-29",
    )

    assert delays == [1.5, 1.5, 1.5]


def test_batch_rejects_reversed_date_range(tmp_path):
    batch = make_downloader(tmp_path)

    with pytest.raises(ValueError, match="on or after"):
        batch.download_range(
            "2026-10-29",
            "2026-10-27",
        )


def test_batch_rejects_unsupported_symbol(tmp_path):
    batch = make_downloader(tmp_path)

    with pytest.raises(ValueError, match="Only XAUUSD"):
        batch.download_range(
            "2026-10-27",
            "2026-10-27",
            symbol="EURUSD",
        )


def test_batch_rejects_unsupported_timeframe(tmp_path):
    batch = make_downloader(tmp_path)

    with pytest.raises(ValueError, match="Supported timeframes"):
        batch.download_range(
            "2026-10-27",
            "2026-10-27",
            timeframe="H1",
        )


def test_batch_enforces_maximum_days(tmp_path):
    batch = make_downloader(
        tmp_path,
        max_days_per_run=2,
    )

    with pytest.raises(ValueError, match="maximum per run"):
        batch.download_range(
            "2026-10-27",
            "2026-10-29",
        )


def test_batch_rejects_invalid_date(tmp_path):
    batch = make_downloader(tmp_path)

    with pytest.raises(ValueError):
        batch.download_range(
            "invalid-date",
            "2026-10-29",
        )


def test_no_data_day_is_not_counted_as_failure(tmp_path, monkeypatch):
    from gis.services.market_data.algospecial_downloader import (
        NoDataAvailableError,
    )

    batch = make_downloader(tmp_path)

    def fake_download_day(**kwargs):
        if kwargs["trading_date"] == "2026-10-28":
            raise NoDataAvailableError("No candle records available")
        return fake_download()

    monkeypatch.setattr(
        batch.downloader,
        "download_day",
        fake_download_day,
    )

    result = batch.download_range(
        "2026-10-27",
        "2026-10-29",
    )

    assert result.downloaded_days == 2
    assert result.skipped_days == 0
    assert result.failed_days == 0
    assert result.no_data_days == 1
    assert result.days[1].status == "NO_DATA"
    assert "No candle records" in result.days[1].error

    report = json.loads(
        __import__("pathlib").Path(result.report_file).read_text(
            encoding="utf-8"
        )
    )
    assert report["no_data_days"] == 1
    assert report["failed_days"] == 0
