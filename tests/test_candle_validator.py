from datetime import datetime, timedelta, timezone
from decimal import Decimal

from gis.services.market_data.csv_parser import CandleRecord
from gis.services.market_data.candle_validator import validate_candles


def make_candle(
    minute: int,
    *,
    timeframe: str = "1m",
    price_type: str = "BID",
    open_price: str = "100",
    high_price: str = "105",
    low_price: str = "95",
    close_price: str = "102",
    volume: str | None = "10",
    duration_minutes: int = 1,
) -> CandleRecord:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(
        minutes=minute
    )

    return CandleRecord(
        open_time=start,
        close_time=start + timedelta(minutes=duration_minutes),
        open_price=Decimal(open_price),
        high_price=Decimal(high_price),
        low_price=Decimal(low_price),
        close_price=Decimal(close_price),
        volume=Decimal(volume) if volume is not None else None,
        price_type=price_type,
        timeframe=timeframe,
    )


def test_valid_candles_are_accepted():
    result = validate_candles([
        make_candle(0),
        make_candle(1),
        make_candle(2),
    ])

    assert len(result.valid_records) == 3
    assert result.rejected_count == 0
    assert not result.errors


def test_invalid_ohlc_is_rejected():
    result = validate_candles([
        make_candle(0, high_price="101", close_price="103")
    ])

    assert result.rejected_count == 1
    assert "high is below open or close" in result.errors[0]


def test_duplicate_timestamp_is_rejected():
    result = validate_candles([
        make_candle(0),
        make_candle(0),
    ])

    assert result.rejected_count == 1
    assert "duplicate timestamp" in result.errors[0]


def test_out_of_order_timestamp_is_rejected():
    result = validate_candles([
        make_candle(2),
        make_candle(1),
    ])

    assert result.rejected_count == 1
    assert "strictly increasing" in result.errors[0]


def test_invalid_record_does_not_break_sequence_tracking():
    result = validate_candles([
        make_candle(0, high_price="90"),
        make_candle(1),
        make_candle(0),
    ])

    assert result.rejected_count == 2
    assert len(result.valid_records) == 1
    assert any("duplicate timestamp" in error for error in result.errors)


def test_negative_volume_is_rejected():
    result = validate_candles([
        make_candle(0, volume="-1")
    ])

    assert result.rejected_count == 1
    assert "volume is negative" in result.errors[0]


def test_unsupported_price_type_is_rejected():
    result = validate_candles([
        make_candle(0, price_type="MID")
    ])

    assert result.rejected_count == 1
    assert "unsupported price_type" in result.errors[0]


def test_time_gap_is_warning_not_rejection():
    result = validate_candles([
        make_candle(0),
        make_candle(3),
    ])

    assert result.rejected_count == 0
    assert len(result.valid_records) == 2
    assert any(w.code == "TIME_GAP" for w in result.warnings)


def test_duration_mismatch_is_warning():
    result = validate_candles([
        make_candle(0, duration_minutes=2)
    ])

    assert result.rejected_count == 0
    assert any(
        w.code == "DURATION_MISMATCH"
        for w in result.warnings
    )


def test_future_close_time_is_incomplete_warning():
    reference = datetime(2026, 1, 1, 0, 0, 30, tzinfo=timezone.utc)

    result = validate_candles(
        [make_candle(0)],
        as_of=reference,
    )

    assert result.rejected_count == 0
    assert any(
        w.code == "INCOMPLETE_CANDLE"
        for w in result.warnings
    )


def test_unknown_timeframe_generates_warning():
    result = validate_candles([
        make_candle(0, timeframe="UNKNOWN")
    ])

    assert result.rejected_count == 0
    assert any(
        w.code == "UNKNOWN_TIMEFRAME"
        for w in result.warnings
    )


def test_empty_input():
    result = validate_candles([])

    assert result.valid_records == ()
    assert result.rejected_count == 0
    assert result.errors == ()
    assert result.warnings == ()
