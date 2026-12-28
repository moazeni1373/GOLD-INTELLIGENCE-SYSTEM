from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

from sqlalchemy import text
from gis.db import engine

API_URL = "https://api.gold-api.com/price/XAU"
PROVIDER_NAME = "Gold-API"
DATASET_NAME = "XAU Spot Price"
INSTRUMENT_SYMBOL = "XAUUSD"


def ingest_price(
    timeout_seconds: int = 20,
    ingestion_run_id: str | None = None,
) -> dict:
    if timeout_seconds <= 0:
        raise ValueError("Request timeout must be positive.")

    if ingestion_run_id is not None:
        try:
            UUID(ingestion_run_id)
        except ValueError as exc:
            raise ValueError("Invalid ingestion_run_id UUID.") from exc

    request = urllib.request.Request(
        API_URL,
        headers={"Accept": "application/json"},
    )

    with urllib.request.urlopen(
        request,
        timeout=timeout_seconds,
    ) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if payload.get("symbol") != "XAU" or payload.get("currency") != "USD":
        raise ValueError("Unexpected provider symbol or currency")

    price = Decimal(str(payload["price"]))

    if not price.is_finite() or price <= 0:
        raise ValueError("Invalid price")

    updated_at = datetime.fromisoformat(
        payload["updatedAt"].replace("Z", "+00:00")
    )

    if updated_at.tzinfo is None or updated_at.utcoffset() is None:
        raise ValueError("Provider timestamp must be timezone-aware")

    with engine.begin() as connection:
        instrument_id = connection.execute(
            text("""
                SELECT instrument_id
                FROM market.instruments
                WHERE symbol = :symbol
                  AND instrument_type = 'SPOT'
                  AND quote_currency = 'USD'
                  AND is_active = TRUE
            """),
            {"symbol": INSTRUMENT_SYMBOL},
        ).scalar_one_or_none()

        source_id = connection.execute(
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
        ).scalar_one_or_none()

        if instrument_id is None:
            raise RuntimeError("XAUUSD instrument not found")

        if source_id is None:
            raise RuntimeError("Gold-API source not found")

        result = connection.execute(
            text("""
                INSERT INTO market.price_observations (
                    instrument_id,
                    source_id,
                    ingestion_run_id,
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
                    CAST(:ingestion_run_id AS uuid),
                    :price,
                    'USD',
                    'REFERENCE',
                    :updated_at,
                    'XAU',
                    CAST(:payload AS jsonb),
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
                "instrument_id": instrument_id,
                "source_id": source_id,
                "ingestion_run_id": ingestion_run_id,
                "price": str(price),
                "updated_at": updated_at,
                "payload": json.dumps(payload),
            },
        )

        observation_id = result.scalar_one_or_none()

        if observation_id is not None:
            ingestion_status = "inserted"
            quality_status = "PENDING"
        else:
            existing = connection.execute(
                text("""
                    SELECT observation_id, quality_status
                    FROM market.price_observations
                    WHERE source_id = :source_id
                      AND instrument_id = :instrument_id
                      AND provider_updated_at = :updated_at
                """),
                {
                    "source_id": source_id,
                    "instrument_id": instrument_id,
                    "updated_at": updated_at,
                },
            ).mappings().one()

            observation_id = existing["observation_id"]
            quality_status = existing["quality_status"]
            ingestion_status = "duplicate_skipped"

    return {
        "status": ingestion_status,
        "observation_id": str(observation_id),
        "ingestion_run_id": ingestion_run_id,
        "instrument": INSTRUMENT_SYMBOL,
        "price": str(price),
        "currency": "USD",
        "provider_updated_at": updated_at.isoformat(),
        "quality_status": quality_status,
    }


def main():
    result = ingest_price()
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"INGESTION FAILED: {type(exc).__name__}: {exc}")
        sys.exit(1)
