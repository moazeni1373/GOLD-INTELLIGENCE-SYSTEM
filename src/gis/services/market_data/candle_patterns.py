
"""Deterministic candlestick pattern recognition."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from gis.services.market_data.candle_features import (
    extract_candle_features,
)

ZERO = Decimal("0")
ONE = Decimal("1")
TWO = Decimal("2")
THREE = Decimal("3")
TEN = Decimal("10")
ONE_HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class CandlePattern:
    name: str
    direction: str
    candle_time: object
    strength: str
    description: str


def _trend(candles: Sequence, index: int, lookback: int = 3) -> str:
    """Determine simple preceding price direction."""
    if index < lookback:
        return "UNKNOWN"

    previous = candles[index - lookback:index]
    first = previous[0].close_price
    last = previous[-1].close_price

    if last > first:
        return "UP"
    if last < first:
        return "DOWN"
    return "SIDEWAYS"


def _pattern(name, direction, candle, strength, description):
    return CandlePattern(
        name=name,
        direction=direction,
        candle_time=candle.open_time,
        strength=strength,
        description=description,
    )


def detect_candle_patterns(
    candles: Sequence,
) -> tuple[CandlePattern, ...]:
    """
    Detect deterministic single- and multi-candle patterns.

    Input candles are sorted chronologically.
    Trend-dependent patterns require three preceding candles.
    """
    ordered = sorted(candles, key=lambda item: item.open_time)
    results: list[CandlePattern] = []

    for index, candle in enumerate(ordered):
        features = extract_candle_features(candle)
        trend = _trend(ordered, index)

        body = features.body_size
        total_range = features.total_range
        upper = features.upper_shadow
        lower = features.lower_shadow

        if total_range <= ZERO:
            continue

        body_ratio = body / total_range

        # Doji
        if body_ratio <= Decimal("0.10"):
            results.append(_pattern(
                "DOJI", "NEUTRAL", candle, "MODERATE",
                "Very small real body relative to total candle range.",
            ))

        # Hammer / Hanging Man
        if (
            lower >= body * TWO
            and upper <= body * Decimal("0.5")
            and body_ratio <= Decimal("0.40")
        ):
            if trend == "DOWN":
                results.append(_pattern(
                    "HAMMER", "BULLISH", candle, "MODERATE",
                    "Long lower shadow after a declining sequence.",
                ))
            elif trend == "UP":
                results.append(_pattern(
                    "HANGING_MAN", "BEARISH", candle, "MODERATE",
                    "Long lower shadow after a rising sequence.",
                ))

        # Inverted Hammer / Shooting Star
        if (
            upper >= body * TWO
            and lower <= body * Decimal("0.5")
            and body_ratio <= Decimal("0.40")
        ):
            if trend == "DOWN":
                results.append(_pattern(
                    "INVERTED_HAMMER", "BULLISH", candle, "MODERATE",
                    "Long upper shadow after a declining sequence.",
                ))
            elif trend == "UP":
                results.append(_pattern(
                    "SHOOTING_STAR", "BEARISH", candle, "MODERATE",
                    "Long upper shadow after a rising sequence.",
                ))

        # Bullish / Bearish Engulfing
        if index >= 1:
            previous = ordered[index - 1]
            prev_body = abs(previous.close_price - previous.open_price)

            bullish_engulfing = (
                previous.close_price < previous.open_price
                and candle.close_price > candle.open_price
                and candle.open_price <= previous.close_price
                and candle.close_price >= previous.open_price
                and body > prev_body
            )

            bearish_engulfing = (
                previous.close_price > previous.open_price
                and candle.close_price < candle.open_price
                and candle.open_price >= previous.close_price
                and candle.close_price <= previous.open_price
                and body > prev_body
            )

            if bullish_engulfing:
                results.append(_pattern(
                    "BULLISH_ENGULFING", "BULLISH", candle, "STRONG",
                    "Bullish real body engulfs the preceding bearish body.",
                ))

            if bearish_engulfing:
                results.append(_pattern(
                    "BEARISH_ENGULFING", "BEARISH", candle, "STRONG",
                    "Bearish real body engulfs the preceding bullish body.",
                ))

        # Morning Star / Evening Star
        if index >= 2:
            first, middle = ordered[index - 2], ordered[index - 1]
            first_body = abs(first.close_price - first.open_price)
            middle_body = abs(middle.close_price - middle.open_price)

            if (
                first.close_price < first.open_price
                and first_body > ZERO
                and middle_body <= first_body * Decimal("0.40")
                and candle.close_price > candle.open_price
                and candle.close_price >= (
                    first.open_price + first.close_price
                ) / TWO
            ):
                results.append(_pattern(
                    "MORNING_STAR", "BULLISH", candle, "STRONG",
                    "Three-candle bullish reversal configuration.",
                ))

            if (
                first.close_price > first.open_price
                and first_body > ZERO
                and middle_body <= first_body * Decimal("0.40")
                and candle.close_price < candle.open_price
                and candle.close_price <= (
                    first.open_price + first.close_price
                ) / TWO
            ):
                results.append(_pattern(
                    "EVENING_STAR", "BEARISH", candle, "STRONG",
                    "Three-candle bearish reversal configuration.",
                ))

    return tuple(results)
