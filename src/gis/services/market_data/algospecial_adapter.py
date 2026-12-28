from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_URL = "https://www.algospecial.com/api/ohlc.php"

SUPPORTED_TIMEFRAMES = {"M1", "M15"}


@dataclass(frozen=True, slots=True)
class AlgoSpecialCandle:
    timestamp_raw: str
    timestamp_naive: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    tick_volume: Decimal | None
    spread_raw: Decimal | None


@dataclass(frozen=True, slots=True)
class AlgoSpecialFetchResult:
    symbol: str
    timeframe: str
    start_date: str
    end_date: str
    provider_rows: int
    records: tuple[AlgoSpecialCandle, ...]


def _decimal(value, field: str) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None

    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(
            f"Invalid decimal in {field}: {value!r}"
        ) from exc

    if not result.is_finite():
        raise ValueError(f"Non-finite decimal in {field}")

    return result


def _parse_candle(row: dict) -> AlgoSpecialCandle:
    required = ("Timestamp", "Open", "High", "Low", "Close")
    missing = [field for field in required if field not in row]

    if missing:
        raise ValueError(f"Missing provider fields: {missing}")

    timestamp_raw = str(row["Timestamp"])

    try:
        timestamp = datetime.strptime(
            timestamp_raw,
            "%Y.%m.%d %H:%M:%S",
        )
    except ValueError as exc:
        raise ValueError(
            f"Invalid provider timestamp: {timestamp_raw!r}"
        ) from exc

    open_price = _decimal(row["Open"], "Open")
    high_price = _decimal(row["High"], "High")
    low_price = _decimal(row["Low"], "Low")
    close_price = _decimal(row["Close"], "Close")

    prices = (open_price, high_price, low_price, close_price)

    if any(value is None or value <= 0 for value in prices):
        raise ValueError(f"Non-positive OHLC price at {timestamp_raw}")

    if high_price < max(open_price, close_price, low_price):
        raise ValueError(f"Invalid High at {timestamp_raw}")

    if low_price > min(open_price, close_price, high_price):
        raise ValueError(f"Invalid Low at {timestamp_raw}")

    tick_volume = _decimal(row.get("TickVolume"), "TickVolume")
    spread_raw = _decimal(row.get("Spread"), "Spread")

    if tick_volume is not None and tick_volume < 0:
        raise ValueError(f"Negative TickVolume at {timestamp_raw}")

    if spread_raw is not None and spread_raw < 0:
        raise ValueError(f"Negative Spread at {timestamp_raw}")

    return AlgoSpecialCandle(
        timestamp_raw=timestamp_raw,
        timestamp_naive=timestamp,
        open_price=open_price,
        high_price=high_price,
        low_price=low_price,
        close_price=close_price,
        tick_volume=tick_volume,
        spread_raw=spread_raw,
    )


def fetch_ohlc(
    symbol: str,
    timeframe: str,
    start_date: str,
    end_date: str,
    timeout: int = 60,
) -> AlgoSpecialFetchResult:
    symbol = symbol.upper()
    timeframe = timeframe.upper()

    if symbol != "XAUUSD":
        raise ValueError("Only XAUUSD is currently enabled")

    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise ValueError(
            f"Unsupported timeframe. Allowed: {sorted(SUPPORTED_TIMEFRAMES)}"
        )

    start = datetime.strptime(start_date, "%Y-%m-%d").date()
    end = datetime.strptime(end_date, "%Y-%m-%d").date()

    if end < start:
        raise ValueError("end_date must not be before start_date")

    params = {
        "symbol": symbol,
        "tf": timeframe,
        "from": start_date,
        "to": end_date,
        "format": "json",
    }

    request = Request(
        f"{API_URL}?{urlencode(params)}",
        headers={"User-Agent": "Gold-Intelligence-System/1.0"},
        method="GET",
    )

    with urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if not isinstance(payload, dict):
        raise ValueError("Unexpected API response: expected JSON object")

    rows = payload.get("data")

    if not isinstance(rows, list):
        raise ValueError("Unexpected API response: data is not a list")

    provider_rows = int(payload.get("rows", len(rows)))

    if provider_rows != len(rows):
        raise ValueError(
            f"Provider row count mismatch: declared={provider_rows}, "
            f"received={len(rows)}"
        )

    records = tuple(_parse_candle(row) for row in rows)

    timestamps = [record.timestamp_naive for record in records]

    if timestamps != sorted(timestamps):
        raise ValueError("Provider records are not chronologically ordered")

    if len(set(timestamps)) != len(timestamps):
        raise ValueError("Duplicate provider timestamps detected")

    return AlgoSpecialFetchResult(
        symbol=symbol,
        timeframe=timeframe,
        start_date=start_date,
        end_date=end_date,
        provider_rows=provider_rows,
        records=records,
    )
