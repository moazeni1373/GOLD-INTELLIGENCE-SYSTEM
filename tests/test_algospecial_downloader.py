import hashlib
import json
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

import gis.services.market_data.algospecial_downloader as downloader_module
from gis.services.market_data.algospecial_downloader import (
    AlgoSpecialDownloader,
    _quality_report,
)


class FakeResponse:
    def __init__(self, content: bytes):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.content


def make_row(timestamp):
    return {
        "timestamp": timestamp,
        "open": "4000.00",
        "high": "4002.00",
        "low": "3998.00",
        "close": "4001.00",
        "tick_volume": 100,
        "spread": 20,
    }


def make_payload(rows=None):
    if rows is None:
        rows = [
            make_row("2026.10.29 10:00:00"),
            make_row("2026.10.29 10:01:00"),
        ]

    return {
        "symbol": "XAUUSD",
        "timeframe": "M1",
        "rows": len(rows),
        "data": rows,
    }


def install_parser_mock(monkeypatch):
    def fake_parse_candle(row):
        return SimpleNamespace(
            timestamp_naive=datetime.strptime(
                row["timestamp"],
                "%Y.%m.%d %H:%M:%S",
            ),
            open_price=Decimal(row["open"]),
            high_price=Decimal(row["high"]),
            low_price=Decimal(row["low"]),
            close_price=Decimal(row["close"]),
            tick_volume=int(row["tick_volume"]),
            spread_raw=Decimal(row["spread"]),
        )

    monkeypatch.setattr(
        downloader_module,
        "_parse_candle",
        fake_parse_candle,
    )


def install_api_response(monkeypatch, payload):
    raw_bytes = json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(
        downloader_module,
        "urlopen",
        lambda request, timeout: FakeResponse(raw_bytes),
    )

    return raw_bytes


def test_download_and_archive_success(tmp_path, monkeypatch):
    install_parser_mock(monkeypatch)

    payload = make_payload()
    raw_bytes = install_api_response(monkeypatch, payload)

    downloader = AlgoSpecialDownloader(
        archive_root=tmp_path,
    )

    result = downloader.download_day("2026-10-29")

    expected_hash = hashlib.sha256(raw_bytes).hexdigest()

    assert result.record_count == 2
    assert result.sha256 == expected_hash
    assert result.duplicate_count == 0
    assert result.out_of_order_count == 0
    assert result.invalid_ohlc_count == 0

    assert (tmp_path / result.raw_file.split("algospecial", 1)[-1].lstrip("\\/")).exists() \
        if not __import__("pathlib").Path(result.raw_file).is_absolute() else __import__("pathlib").Path(result.raw_file).exists()

    assert __import__("pathlib").Path(result.raw_file).read_bytes() == raw_bytes
    assert __import__("pathlib").Path(result.manifest_file).exists()
    assert __import__("pathlib").Path(result.quality_report_file).exists()


def test_manifest_and_quality_report_content(tmp_path, monkeypatch):
    install_parser_mock(monkeypatch)
    install_api_response(monkeypatch, make_payload())

    downloader = AlgoSpecialDownloader(archive_root=tmp_path)
    result = downloader.download_day("2026-10-29")

    manifest = json.loads(
        __import__("pathlib").Path(result.manifest_file).read_text(
            encoding="utf-8"
        )
    )

    quality = json.loads(
        __import__("pathlib").Path(result.quality_report_file).read_text(
            encoding="utf-8"
        )
    )

    assert manifest["provider"] == "AlgoSpecial"
    assert manifest["symbol"] == "XAUUSD"
    assert manifest["timeframe"] == "M1"
    assert manifest["requested_date"] == "2026-10-29"
    assert manifest["sha256"] == result.sha256
    assert manifest["timestamp_conversion_performed"] is False

    assert quality["record_count"] == 2
    assert quality["timestamp_conversion_performed"] is False
    assert quality["tick_volume_semantics"] == "TICK_VOLUME"
    assert quality["gaps_are_observations_not_automatic_rejections"] is True


def test_repeated_download_does_not_duplicate_raw_archive(
    tmp_path,
    monkeypatch,
):
    install_parser_mock(monkeypatch)
    install_api_response(monkeypatch, make_payload())

    downloader = AlgoSpecialDownloader(archive_root=tmp_path)

    first = downloader.download_day("2026-10-29")
    second = downloader.download_day("2026-10-29")

    assert first.sha256 == second.sha256
    assert first.raw_file == second.raw_file

    raw_files = [p for p in tmp_path.rglob("*.json") if not p.name.endswith((".manifest.json", ".quality.json"))]

    assert len(raw_files) == 1


def test_invalid_json_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(
        downloader_module,
        "urlopen",
        lambda request, timeout: FakeResponse(b"{invalid json"),
    )

    downloader = AlgoSpecialDownloader(
        archive_root=tmp_path,
        retries=0,
    )

    with pytest.raises(json.JSONDecodeError):
        downloader.download_day("2026-10-29")

    assert not list(tmp_path.rglob("*.json"))


def test_row_count_mismatch_is_rejected(tmp_path, monkeypatch):
    install_parser_mock(monkeypatch)

    payload = make_payload()
    payload["rows"] = 99

    install_api_response(monkeypatch, payload)

    downloader = AlgoSpecialDownloader(archive_root=tmp_path)

    with pytest.raises(ValueError, match="Row count mismatch"):
        downloader.download_day("2026-10-29")

    assert not list(tmp_path.rglob("*.json"))


def test_wrong_symbol_is_rejected(tmp_path, monkeypatch):
    payload = make_payload()
    payload["symbol"] = "EURUSD"

    install_api_response(monkeypatch, payload)

    downloader = AlgoSpecialDownloader(archive_root=tmp_path)

    with pytest.raises(ValueError, match="unexpected symbol"):
        downloader.download_day("2026-10-29")


def test_records_outside_requested_date_are_rejected(
    tmp_path,
    monkeypatch,
):
    install_parser_mock(monkeypatch)

    payload = make_payload([
        make_row("2026.10.30 00:00:00"),
    ])

    install_api_response(monkeypatch, payload)

    downloader = AlgoSpecialDownloader(archive_root=tmp_path)

    with pytest.raises(ValueError, match="outside requested date"):
        downloader.download_day("2026-10-29")

    assert not list(tmp_path.rglob("*.json"))


def test_http_503_is_retried(tmp_path, monkeypatch):
    install_parser_mock(monkeypatch)

    raw_bytes = json.dumps(make_payload()).encode("utf-8")
    calls = {"count": 0}

    def fake_urlopen(request, timeout):
        calls["count"] += 1

        if calls["count"] == 1:
            raise HTTPError(
                url=request.full_url,
                code=503,
                msg="Service Unavailable",
                hdrs=None,
                fp=None,
            )

        return FakeResponse(raw_bytes)

    monkeypatch.setattr(
        downloader_module,
        "urlopen",
        fake_urlopen,
    )
    monkeypatch.setattr(
        downloader_module.time,
        "sleep",
        lambda seconds: None,
    )

    downloader = AlgoSpecialDownloader(
        archive_root=tmp_path,
        retries=2,
    )

    result = downloader.download_day("2026-10-29")

    assert calls["count"] == 2
    assert result.record_count == 2


def test_quality_report_detects_duplicates_order_and_gaps():
    def candle(timestamp):
        return SimpleNamespace(
            timestamp_naive=datetime.fromisoformat(timestamp),
            open_price=Decimal("100"),
            high_price=Decimal("102"),
            low_price=Decimal("98"),
            close_price=Decimal("101"),
        )

    records = [
        candle("2026-10-29T10:00:00"),
        candle("2026-10-29T10:00:00"),
        candle("2026-10-29T10:03:00"),
        candle("2026-10-29T10:02:00"),
    ]

    report = _quality_report(records, "M1")

    assert report["duplicate_count"] == 1
    assert report["out_of_order_count"] == 1
    assert report["gap_count"] == 1
    assert report["missing_intervals_estimate"] == 2
    assert report["invalid_ohlc_count"] == 0


def test_quality_report_detects_invalid_ohlc():
    invalid_candle = SimpleNamespace(
        timestamp_naive=datetime(2026, 10, 29, 10, 0, 0),
        open_price=Decimal("100"),
        high_price=Decimal("99"),
        low_price=Decimal("98"),
        close_price=Decimal("101"),
    )

    report = _quality_report([invalid_candle], "M1")

    assert report["invalid_ohlc_count"] == 1



def test_empty_provider_response_is_rejected_without_archive(
    tmp_path,
    monkeypatch,
):
    from gis.services.market_data.algospecial_downloader import (
        NoDataAvailableError,
    )

    install_parser_mock(monkeypatch)
    install_api_response(monkeypatch, make_payload([]))

    downloader = AlgoSpecialDownloader(archive_root=tmp_path)

    with pytest.raises(NoDataAvailableError, match="No candle records"):
        downloader.download_day("2026-10-29")

    assert not list(tmp_path.rglob("*.manifest.json"))
    assert not list(tmp_path.rglob("*.quality.json"))
    assert not list(tmp_path.rglob("*.json"))
