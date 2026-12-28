from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from gis.services.market_data.candle_features import (
    calculate_atr,
    extract_candle_features,
    extract_candle_features_batch,
)


def make_candle(
    index=0,
    open_price="100",
    high_price="110",
    low_price="95",
    close_price="108",
):
    open_time = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    ) + timedelta(hours=index)

    return SimpleNamespace(
        open_time=open_time,
        open_price=Decimal(open_price),
        high_price=Decimal(high_price),
        low_price=Decimal(low_price),
        close_price=Decimal(close_price),
    )


def test_bullish_candle_features():
    candle = make_candle()

    result = extract_candle_features(candle)

    assert result.direction == "BULLISH"
    assert result.total_range == Decimal("15")
    assert result.body_size == Decimal("8")
    assert result.upper_shadow == Decimal("2")
    assert result.lower_shadow == Decimal("5")
    assert result.body_to_range_ratio == Decimal("8") / Decimal("15")
    assert result.close_position == Decimal("13") / Decimal("15")


def test_bearish_candle_features():
    candle = make_candle(
        open_price="108",
        high_price="110",
        low_price="95",
        close_price="100",
    )

    result = extract_candle_features(candle)

    assert result.direction == "BEARISH"
    assert result.body_size == Decimal("8")
    assert result.upper_shadow == Decimal("2")
    assert result.lower_shadow == Decimal("5")


def test_neutral_candle_features():
    candle = make_candle(
        open_price="100",
        high_price="110",
        low_price="95",
        close_price="100",
    )

    result = extract_candle_features(candle)

    assert result.direction == "NEUTRAL"
    assert result.body_size == Decimal("0")


def test_flat_candle_zero_range():
    candle = make_candle(
        open_price="100",
        high_price="100",
        low_price="100",
        close_price="100",
    )

    result = extract_candle_features(candle)

    assert result.total_range == Decimal("0")
    assert result.body_to_range_ratio is None
    assert result.close_position is None


def test_batch_features_are_chronological():
    candles = [
        make_candle(index=2),
        make_candle(index=0),
        make_candle(index=1),
    ]

    results = extract_candle_features_batch(candles)

    assert len(results) == 3
    assert results[0].open_time < results[1].open_time
    assert results[1].open_time < results[2].open_time


def test_atr_requires_sufficient_history():
    candles = [
        make_candle(index=0),
        make_candle(index=1),
    ]

    assert calculate_atr(candles, period=14) is None


def test_atr_simple_range():
    candles = [
        make_candle(
            index=0,
            open_price="100",
            high_price="110",
            low_price="100",
            close_price="105",
        ),
        make_candle(
            index=1,
            open_price="105",
            high_price="115",
            low_price="105",
            close_price="110",
        ),
        make_candle(
            index=2,
            open_price="110",
            high_price="120",
            low_price="110",
            close_price="115",
        ),
    ]

    result = calculate_atr(candles, period=3)

    assert result == Decimal("10")


def test_atr_includes_previous_close_gap():
    candles = [
        make_candle(
            index=0,
            open_price="100",
            high_price="105",
            low_price="95",
            close_price="100",
        ),
        make_candle(
            index=1,
            open_price="110",
            high_price="115",
            low_price="108",
            close_price="112",
        ),
    ]

    result = calculate_atr(candles, period=2)

    # TR1 = 10
    # TR2 = max(7, 15, 8) = 15
    assert result == Decimal("12.5")


def test_atr_accepts_descending_input():
    candles = [
        make_candle(index=2),
        make_candle(index=1),
        make_candle(index=0),
    ]

    result = calculate_atr(candles, period=3)

    assert result == Decimal("15")


def test_atr_rejects_invalid_period():
    with pytest.raises(ValueError):
        calculate_atr(
            [make_candle()],
            period=0,
        )