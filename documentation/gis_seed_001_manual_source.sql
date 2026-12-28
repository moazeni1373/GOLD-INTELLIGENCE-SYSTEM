-- GIS Seed 001: internal manual data source
-- Purpose: register the GIS-controlled manual data-entry channel.
-- This does NOT claim that any external market-data provider is connected.
-- Idempotent: safe to execute more than once.

BEGIN;

INSERT INTO evidence.sources (
    provider_name,
    dataset_name,
    source_type,
    access_method,
    reliability_score,
    license_status,
    website_url,
    is_active
)
SELECT
    'GIS Internal',
    'Manual Market Data',
    'MANUAL',
    'MANUAL',
    NULL,
    'MANUAL_IMPORT',
    NULL,
    TRUE
WHERE NOT EXISTS (
    SELECT 1
    FROM evidence.sources
    WHERE provider_name = 'GIS Internal'
      AND dataset_name = 'Manual Market Data'
      AND source_type = 'MANUAL'
      AND access_method = 'MANUAL'
);

COMMIT;

-- Verification:
SELECT
    source_id,
    provider_name,
    dataset_name,
    source_type,
    access_method,
    reliability_score,
    license_status,
    is_active
FROM evidence.sources
WHERE provider_name = 'GIS Internal'
  AND dataset_name = 'Manual Market Data';
