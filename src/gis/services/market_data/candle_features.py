"""Deterministic candlestick feature extraction and ATR calculation."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Sequence


ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class CandleFeatures:
    open_time: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal

    direction: str

    total_range: Decimal
    body_size: Decimal
    upper_shadow: Decimal
    lower_shadow: Decimal

    body_to_range_ratio: Decimal | None
    close_position: Decimal | None


def extract_candle_features(candle) -> CandleFeatures:
    """Extract descriptive geometric features from one OHLC candle."""

    open_price = candle.open_price
    high_price = candle.high_price
    low_price = candle.low_price
    close_price = candle.close_price

    total_range = high_price - low_price
    body_size = abs(close_price - open_price)

    upper_shadow = high_price - max(open_price, close_price)
    lower_shadow = min(open_price, close_price) - low_price

    if close_price > open_price:
        direction = "BULLISH"
    elif close_price < open_price:
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"

    if total_range > ZERO:
        body_to_range_ratio = body_size / total_range
        close_position = (close_price - low_price) / total_range
    else:
        body_to_range_ratio = None
        close_position = None

    return CandleFeatures(
        open_time=candle.open_time,
        open_price=open_price,
        high_price=high_price,
        low_price=low_price,
        close_price=close_price,
        direction=direction,
        total_range=total_range,
        body_size=body_size,
        upper_shadow=upper_shadow,
        lower_shadow=lower_shadow,
        body_to_range_ratio=body_to_range_ratio,
        close_position=close_position,
    )


def calculate_atr(
    candles: Sequence,
    period: int = 14,
) -> Decimal | None:
    """
    Calculate Simple Average True Range over the latest `period` candles.

    Returns None when fewer than `period` candles are available.
    Input candles may be in ascending or descending time order.
    """

    if period <= 0:
        raise ValueError("ATR period must be greater than zero.")

    if len(candles) < period:
        return None

    ordered = sorted(candles, key=lambda item: item.open_time)

    true_ranges: list[Decimal] = []

    previous_close: Decimal | None = None

    for candle in ordered:
        high_price = candle.high_price
        low_price = candle.low_price
        close_price = candle.close_price

        high_low = high_price - low_price

        if previous_close is None:
            true_range = high_low
        else:
            high_previous_close = abs(high_price - previous_close)
            low_previous_close = abs(low_price - previous_close)

            true_range = max(
                high_low,
                high_previous_close,
                low_previous_close,
            )

        true_ranges.append(true_range)
        previous_close = close_price

    latest_ranges = true_ranges[-period:]

    return sum(latest_ranges, ZERO) / Decimal(period)


def extract_candle_features_batch(
    candles: Sequence,
) -> tuple[CandleFeatures, ...]:
    """Extract features from candles in chronological order."""

    ordered = sorted(candles, key=lambda item: item.open_time)

    return tuple(
        extract_candle_features(candle)
        for candle in ordered
    )