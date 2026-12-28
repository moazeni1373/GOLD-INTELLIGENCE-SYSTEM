from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CandleRecord:
    open_time: datetime
    close_time: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: Decimal | None
    price_type: str
    timeframe: str = "1m"
    volume_type: str = "REPORTED"
    data_origin: str = "DIRECT"
    source_timeframe: str | None = None


REQUIRED_COLUMNS = {
    "timestamp", "open", "high", "low", "close", "volume"
}


def _decimal(value: str | None, field: str) -> Decimal | None:
    if value is None or value.strip() == "":
        return None

    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal in {field}: {value!r}") from exc

    if not result.is_finite():
        raise ValueError(f"Non-finite decimal in {field}: {value!r}")

    return result


def parse_dukascopy_csv(
    file_path: str | Path,
    price_type: str,
) -> list[CandleRecord]:
    price_type = price_type.upper()
    if price_type not in {"BID", "ASK"}:
        raise ValueError("price_type must be BID or ASK")

    path = Path(file_path)
    records: list[CandleRecord] = []

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)

        if not reader.fieldnames:
            raise ValueError("CSV has no header")

        missing = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing:
            raise ValueError(f"CSV missing columns: {sorted(missing)}")

        for line_number, row in enumerate(reader, start=2):
            try:
                timestamp_ms = int(row["timestamp"])
                if timestamp_ms < 0:
                    raise ValueError("Negative timestamp")

                open_time = datetime.fromtimestamp(
                    timestamp_ms / 1000, tz=timezone.utc
                )

                if timestamp_ms % 60000 != 0:
                    raise ValueError(
                        "M1 timestamp is not aligned to a minute"
                    )

                records.append(
                    CandleRecord(
                        open_time=open_time,
                        close_time=open_time + timedelta(minutes=1),
                        open_price=_decimal(row["open"], "open"),
                        high_price=_decimal(row["high"], "high"),
                        low_price=_decimal(row["low"], "low"),
                        close_price=_decimal(row["close"], "close"),
                        volume=_decimal(row["volume"], "volume"),
                        price_type=price_type,
                    )
                )
            except (ValueError, TypeError, OverflowError) as exc:
                raise ValueError(
                    f"CSV line {line_number}: {exc}"
                ) from exc

    return records
