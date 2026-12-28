from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import create_engine, text

# Run from the GIS project root:
# python .\scripts\ingest_gold_api_price.py

API_URL = "https://api.gold-api.com/price/XAU"
PROVIDER_NAME = "Gold-API"
DATASET_NAME = "XAU Spot Price"
INSTRUMENT_SYMBOL = "XAUUSD"
TIMEOUT_SECONDS = 20


def fetch_payload() -> dict:
    request = urllib.request.Request(
        API_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": "Gold-Intelligence-System/0.1",
        },
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        if response.status != 200:
            raise RuntimeError(f"Gold-API returned HTTP {response.status}")
        payload = json.loads(response.read().decode("utf-8"))

    if payload.get("symbol") != "XAU":
        raise ValueError(f"Unexpected provider symbol: {payload.get('symbol')!r}")
    if payload.get("currency") != "USD":
        raise ValueError(f"Unexpected quote currency: {payload.get('currency')!r}")

    try:
        price = Decimal(str(payload["price"]))
    except (KeyError, InvalidOperation) as exc:
        raise ValueError("Missing or invalid price in provider response") from exc

    if not price.is_finite() or price <= 0:
        raise ValueError(f"Invalid price value: {price}")

    if not payload.get("updatedAt"):
        raise ValueError("Provider response is missing updatedAt")

    return payload


def main() -> int:
    # Import the existing project settings; no credentials are embedded here.
    from gis.config import get_settings

    payload = fetch_payload()
    provider_updated_at = datetime.fromisoformat(
        payload["updatedAt"].replace("Z", "+00:00")
    )
    if provider_updated_at.tzinfo is None:
        raise ValueError("Provider timestamp must include a timezone")

    engine = create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
    )

    try:
        with engine.begin() as connection:
            instrument = connection.execute(
                text("""
                    SELECT instrument_id
                    FROM market.instruments
                    WHERE symbol = :symbol
                      AND instrument_type = 'SPOT'
                      AND quote_currency = 'USD'
                      AND is_active = TRUE
                """),
                {"symbol": INSTRUMENT_SYMBOL},
            ).mappings().one_or_none()

            if instrument is None:
                raise RuntimeError(
                    "Active USD-quoted SPOT instrument XAUUSD was not found."
                )

            source = connection.execute(
                text("""
                    SELECT source_id
                    FROM evidence.sources
                    WHERE provider_name = :provider
                      AND dataset_name = :dataset
                      AND is_active = TRUE
                """),
                {
                    "provider": PROVIDER_NAME,
                    "dataset": DATASET_NAME,
                },
            ).mappings().one_or_none()

            if source is None:
                raise RuntimeError("Active Gold-API source was not found.")

            result = connection.execute(
                text("""
                    INSERT INTO market.price_observations (
                        instrument_id,
                        source_id,
                        observed_price,
                        currency_code,
                        price_basis,
                        provider_updated_at,
                        provider_symbol,
                        raw_payload,
                        quality_status
                    )
                    VALUES (
                        :instrument_id,
                        :source_id,
                        :price,
                        'USD',
                        'REFERENCE',
                        :provider_updated_at,
                        'XAU',
                        CAST(:raw_payload AS jsonb),
                        'PENDING'
                    )
                    ON CONFLICT (
                        source_id,
                        instrument_id,
                        provider_updated_at
                    ) DO NOTHING
                    RETURNING observation_id
                """),
                {
                    "instrument_id": instrument["instrument_id"],
                    "source_id": source["source_id"],
                    "price": payload["price"],
                    "provider_updated_at": provider_updated_at,
                    "raw_payload": json.dumps(payload, separators=(",", ":")),
                },
            )

            inserted_id = result.scalar_one_or_none()

            if inserted_id is None:
                existing = connection.execute(
                    text("""
                        SELECT observation_id
                        FROM market.price_observations
                        WHERE source_id = :source_id
                          AND instrument_id = :instrument_id
                          AND provider_updated_at = :provider_updated_at
                    """),
                    {
                        "source_id": source["source_id"],
                        "instrument_id": instrument["instrument_id"],
                        "provider_updated_at": provider_updated_at,
                    },
                ).scalar_one()
                status = "duplicate_skipped"
                observation_id = str(existing)
            else:
                status = "inserted"
                observation_id = str(inserted_id)

        print(json.dumps({
            "status": status,
            "observation_id": observation_id,
            "instrument": INSTRUMENT_SYMBOL,
            "provider": PROVIDER_NAME,
            "price": str(Decimal(str(payload["price"]))),
            "currency": payload["currency"],
            "provider_updated_at": provider_updated_at.isoformat(),
            "received_at_utc": datetime.now(timezone.utc).isoformat(),
            "quality_status": "PENDING",
        }, indent=2))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"INGESTION FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
