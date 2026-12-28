import json

from gis.services.market_data.algospecial_historical_quality import (
    AlgoSpecialHistoricalQualityAnalyzer,
    distribution,
    write_reports,
)


def make_archive(tmp_path, rows):
    folder = tmp_path / "2026" / "10" / "01"
    folder.mkdir(parents=True)
    (folder / "sample.json").write_text(
        json.dumps({"data": rows}), encoding="utf-8"
    )
    return tmp_path


def row(ts, o=100, h=102, low=99, c=101, volume=10, spread=5):
    return {
        "Timestamp": ts,
        "Open": o,
        "High": h,
        "Low": low,
        "Close": c,
        "TickVolume": volume,
        "Spread": spread,
    }


def test_valid_records_and_distributions(tmp_path):
    root = make_archive(tmp_path, [
        row("2026.10.01 00:00:00"),
        row("2026.10.01 00:01:00", c=102),
    ])
    report = AlgoSpecialHistoricalQualityAnalyzer(root).analyze()
    assert report["valid_records"] == 2
    assert report["invalid_records"] == 0
    assert report["quality_status"] == "PASS"
    assert report["distributions"]["tick_volume"]["mean"] == 10


def test_detects_ohlc_shape_violation(tmp_path):
    root = make_archive(tmp_path, [
        row("2026.10.01 00:00:00", h=98),
    ])
    report = AlgoSpecialHistoricalQualityAnalyzer(root).analyze()
    assert report["invalid_records"] == 1
    assert report["issue_counts"]["OHLC_SHAPE_VIOLATION"] == 1


def test_detects_duplicate_timestamp(tmp_path):
    root = make_archive(tmp_path, [
        row("2026.10.01 00:00:00"),
        row("2026.10.01 00:00:00"),
    ])
    report = AlgoSpecialHistoricalQualityAnalyzer(root).analyze()
    assert report["issue_counts"]["DUPLICATE_TIMESTAMP"] == 1
    assert report["quality_status"] == "REVIEW_REQUIRED"


def test_detects_time_gap(tmp_path):
    root = make_archive(tmp_path, [
        row("2026.10.01 00:00:00"),
        row("2026.10.01 00:03:00"),
    ])
    report = AlgoSpecialHistoricalQualityAnalyzer(root).analyze()
    assert report["issue_counts"]["TIME_GAP"] == 1


def test_zero_spread_and_flat_candle(tmp_path):
    root = make_archive(tmp_path, [
        row("2026.10.01 00:00:00", o=100, h=100, low=100, c=100,
            volume=0, spread=0),
    ])
    report = AlgoSpecialHistoricalQualityAnalyzer(root).analyze()
    assert report["issue_counts"]["FLAT_CANDLE"] == 1
    assert report["issue_counts"]["ZERO_TICK_VOLUME"] == 1
    assert report["issue_counts"]["ZERO_SPREAD"] == 1


def test_writes_json_and_markdown(tmp_path):
    root = make_archive(tmp_path / "archive", [
        row("2026.10.01 00:00:00"),
    ])
    report = AlgoSpecialHistoricalQualityAnalyzer(root).analyze()
    json_path, md_path = write_reports(report, tmp_path / "reports")
    assert json_path.exists()
    assert md_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8"))["valid_records"] == 1


def test_distribution_empty():
    assert distribution([]) == {"count": 0}
