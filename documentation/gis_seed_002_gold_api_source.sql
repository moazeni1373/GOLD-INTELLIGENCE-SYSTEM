-- GIS Seed 002: register Gold-API as an external XAU spot-price source.
-- This registers provider metadata only. It does NOT download or insert market prices.
-- The provider states that its real-time price endpoint is free and does not
-- require an API key. Its Terms permit commercial API use but disclaim data accuracy.
-- Treat the feed as an indicative reference source, not an exchange execution quote.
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
    'Gold-API',
    'XAU Spot Price',
    'COMMERCIAL',
    'REST_API',
    NULL,
    'FREE_PUBLIC',
    'https://gold-api.com',
    TRUE
WHERE NOT EXISTS (
    SELECT 1
    FROM evidence.sources
    WHERE provider_name = 'Gold-API'
      AND dataset_name = 'XAU Spot Price'
      AND source_type = 'COMMERCIAL'
      AND access_method = 'REST_API'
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
    website_url,
    is_active
FROM evidence.sources
WHERE provider_name = 'Gold-API'
  AND dataset_name = 'XAU Spot Price';
