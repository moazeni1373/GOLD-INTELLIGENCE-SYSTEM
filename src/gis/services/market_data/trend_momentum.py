
"""Deterministic trend and momentum analysis using OHLC close prices."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence


ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class TrendMomentumAnalysis:
    trend: str
    momentum: str
    ema_fast: Decimal | None
    ema_slow: Decimal | None
    rsi: Decimal | None
    roc: Decimal | None
    data_points: int


def calculate_ema(
    values: Sequence[Decimal],
    period: int,
) -> Decimal | None:
    """Calculate EMA using an SMA seed and standard smoothing."""
    if period <= 0:
        raise ValueError("EMA period must be greater than zero.")

    if len(values) < period:
        return None

    multiplier = Decimal("2") / Decimal(period + 1)
    ema = sum(values[:period], ZERO) / Decimal(period)

    for value in values[period:]:
        ema = (value - ema) * multiplier + ema

    return ema


def calculate_rsi(
    values: Sequence[Decimal],
    period: int = 14,
) -> Decimal | None:
    """Calculate RSI using simple average gains and losses."""
    if period <= 0:
        raise ValueError("RSI period must be greater than zero.")

    if len(values) < period + 1:
        return None

    changes = [
        values[index] - values[index - 1]
        for index in range(1, len(values))
    ]

    recent = changes[-period:]

    gains = [
        change if change > ZERO else ZERO
        for change in recent
    ]
    losses = [
        abs(change) if change < ZERO else ZERO
        for change in recent
    ]

    average_gain = sum(gains, ZERO) / Decimal(period)
    average_loss = sum(losses, ZERO) / Decimal(period)

    if average_loss == ZERO:
        return Decimal("100") if average_gain > ZERO else Decimal("50")

    relative_strength = average_gain / average_loss
    return ONE_HUNDRED - (
        ONE_HUNDRED / (Decimal("1") + relative_strength)
    )


def calculate_roc(
    values: Sequence[Decimal],
    period: int = 10,
) -> Decimal | None:
    """Calculate Rate of Change as a percentage."""
    if period <= 0:
        raise ValueError("ROC period must be greater than zero.")

    if len(values) <= period:
        return None

    reference = values[-period - 1]
    if reference == ZERO:
        return None

    return (
        (values[-1] - reference)
        / reference
        * ONE_HUNDRED
    )


def analyze_trend_momentum(
    candles: Sequence,
    *,
    fast_period: int = 9,
    slow_period: int = 21,
    rsi_period: int = 14,
    roc_period: int = 10,
) -> TrendMomentumAnalysis:
    """Analyze trend and momentum from chronologically ordered candles."""
    if fast_period <= 0 or slow_period <= 0:
        raise ValueError("EMA periods must be greater than zero.")

    if fast_period >= slow_period:
        raise ValueError("fast_period must be smaller than slow_period.")

    ordered = sorted(candles, key=lambda item: item.open_time)
    closes = [item.close_price for item in ordered]

    fast = calculate_ema(closes, fast_period)
    slow = calculate_ema(closes, slow_period)
    rsi = calculate_rsi(closes, rsi_period)
    roc = calculate_roc(closes, roc_period)

    if fast is None or slow is None:
        trend = "INSUFFICIENT_DATA"
    elif closes[-1] > fast and fast > slow:
        trend = "UPTREND"
    elif closes[-1] < fast and fast < slow:
        trend = "DOWNTREND"
    else:
        trend = "SIDEWAYS"

    if rsi is None or roc is None:
        momentum = "INSUFFICIENT_DATA"
    elif rsi >= Decimal("55") and roc > ZERO:
        momentum = "BULLISH"
    elif rsi <= Decimal("45") and roc < ZERO:
        momentum = "BEARISH"
    else:
        momentum = "NEUTRAL"

    return TrendMomentumAnalysis(
        trend=trend,
        momentum=momentum,
        ema_fast=fast,
        ema_slow=slow,
        rsi=rsi,
        roc=roc,
        data_points=len(closes),
    )
