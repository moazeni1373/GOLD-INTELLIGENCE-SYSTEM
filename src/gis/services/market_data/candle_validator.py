from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from gis.services.market_data.csv_parser import CandleRecord


@dataclass(frozen=True, slots=True)
class QualityWarning:
    record_index: int
    timestamp: datetime
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class ValidationResult:
    valid_records: tuple[CandleRecord, ...]
    rejected_count: int
    errors: tuple[str, ...]
    warnings: tuple[QualityWarning, ...] = ()


_TIMEFRAME_PATTERN = re.compile(r"^(\d+)(m|h|d)$", re.IGNORECASE)


def _timeframe_duration(timeframe: str) -> timedelta | None:
    match = _TIMEFRAME_PATTERN.fullmatch(timeframe.strip())

    if not match:
        return None

    value = int(match.group(1))
    unit = match.group(2).lower()

    if value <= 0:
        return None

    if unit == "m":
        return timedelta(minutes=value)
    if unit == "h":
        return timedelta(hours=value)
    if unit == "d":
        return timedelta(days=value)

    return None


def validate_candles(
    records: list[CandleRecord],
    as_of: datetime | None = None,
) -> ValidationResult:
    valid: list[CandleRecord] = []
    errors: list[str] = []
    warnings: list[QualityWarning] = []

    seen_times: set[datetime] = set()
    previous_time: datetime | None = None
    previous_timezone_aware: bool | None = None

    for index, candle in enumerate(records):
        problems: list[str] = []
        prices = (
            candle.open_price,
            candle.high_price,
            candle.low_price,
            candle.close_price,
        )

        current_time = candle.open_time
        is_aware = (
            current_time.tzinfo is not None
            and current_time.utcoffset() is not None
        )

        if previous_timezone_aware is None:
            previous_timezone_aware = is_aware
        elif previous_timezone_aware != is_aware:
            problems.append(
                "timestamps must use a consistent timezone convention"
            )

        if any(price is None or price <= 0 for price in prices):
            problems.append("OHLC prices must be positive")

        if not any(price is None for price in prices):
            if candle.high_price < max(
                candle.open_price, candle.close_price
            ):
                problems.append("high is below open or close")

            if candle.low_price > min(
                candle.open_price, candle.close_price
            ):
                problems.append("low is above open or close")

            if candle.high_price < candle.low_price:
                problems.append("high is below low")

        if candle.volume is not None and candle.volume < 0:
            problems.append("volume is negative")

        if candle.close_time <= candle.open_time:
            problems.append("close_time must be after open_time")

        duration = _timeframe_duration(candle.timeframe)

        if duration is None:
            warnings.append(QualityWarning(
                index, current_time, "UNKNOWN_TIMEFRAME",
                f"Unsupported timeframe: {candle.timeframe!r}",
            ))
        elif candle.close_time > candle.open_time:
            actual_duration = candle.close_time - candle.open_time
            if actual_duration != duration:
                warnings.append(QualityWarning(
                    index, current_time, "DURATION_MISMATCH",
                    f"Expected duration {duration}, got {actual_duration}",
                ))

        if candle.price_type not in {"BID", "ASK"}:
            problems.append("unsupported price_type")

        if current_time in seen_times:
            problems.append("duplicate timestamp")

        if previous_time is not None:
            try:
                delta = current_time - previous_time

                if delta <= timedelta(0):
                    problems.append(
                        "timestamps are not strictly increasing"
                    )
                elif duration is not None and delta > duration:
                    missing = max(
                        0,
                        int(delta.total_seconds() // duration.total_seconds()) - 1,
                    )
                    warnings.append(QualityWarning(
                        index,
                        current_time,
                        "TIME_GAP",
                        f"Gap detected: {delta}; approximately "
                        f"{missing} missing intervals",
                    ))
            except TypeError:
                problems.append(
                    "timestamps have incompatible timezone information"
                )

        if as_of is not None:
            try:
                if candle.close_time > as_of:
                    warnings.append(QualityWarning(
                        index,
                        current_time,
                        "INCOMPLETE_CANDLE",
                        "Candle close_time is later than the reference time",
                    ))
            except TypeError:
                warnings.append(QualityWarning(
                    index,
                    current_time,
                    "AS_OF_TIMEZONE_MISMATCH",
                    "Cannot compare candle time with as_of",
                ))

        if problems:
            errors.append(
                f"Record {index} ({current_time.isoformat()}): "
                + "; ".join(problems)
            )
        else:
            valid.append(candle)

        # Always advance the sequence tracker, even for invalid records.
        seen_times.add(current_time)
        previous_time = current_time

    return ValidationResult(
        valid_records=tuple(valid),
        rejected_count=len(records) - len(valid),
        errors=tuple(errors),
        warnings=tuple(warnings),
    )
