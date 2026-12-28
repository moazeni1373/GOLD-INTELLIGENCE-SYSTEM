-- GIS Migration 003: normalized point-in-time price observations.
-- A Gold-API spot price is a reference observation, NOT a bid/ask quote or trade.
-- This table is intentionally not time-partitioned at the initial low volume.

BEGIN;

CREATE TABLE IF NOT EXISTS market.price_observations (
    observation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    instrument_id uuid NOT NULL
        REFERENCES market.instruments (instrument_id) ON DELETE RESTRICT,
    source_id uuid NOT NULL
        REFERENCES evidence.sources (source_id) ON DELETE RESTRICT,
    observed_price numeric(20,8) NOT NULL,
    currency_code varchar(10) NOT NULL,
    price_basis varchar(20) NOT NULL DEFAULT 'REFERENCE',
    provider_updated_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    provider_symbol varchar(50) NOT NULL,
    raw_payload jsonb NOT NULL,
    quality_status varchar(15) NOT NULL DEFAULT 'PENDING',
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_price_observation_price CHECK (observed_price > 0),
    CONSTRAINT chk_price_observation_basis CHECK (
        price_basis IN ('REFERENCE', 'MID', 'INDICATIVE')
    ),
    CONSTRAINT chk_price_observation_quality CHECK (
        quality_status IN ('PENDING', 'VALID', 'WARNING', 'REJECTED')
    ),
    CONSTRAINT uq_price_observation_source_instrument_time
        UNIQUE (source_id, instrument_id, provider_updated_at)
);

CREATE INDEX IF NOT EXISTS idx_price_observations_instrument_time
    ON market.price_observations (instrument_id, provider_updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_price_observations_source_time
    ON market.price_observations (source_id, received_at DESC);

COMMIT;
