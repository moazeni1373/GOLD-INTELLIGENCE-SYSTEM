BEGIN;

CREATE TABLE evidence.source_availability_policies (
    policy_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    source_id UUID NOT NULL
        REFERENCES evidence.sources(source_id)
        ON DELETE RESTRICT,

    policy_version INTEGER NOT NULL,

    schedule_mode VARCHAR(30) NOT NULL DEFAULT 'MARKET_CALENDAR',

    polling_interval_seconds INTEGER NOT NULL,
    request_timeout_seconds INTEGER NOT NULL,

    freshness_warning_seconds INTEGER NOT NULL,
    stale_threshold_seconds INTEGER NOT NULL,

    max_requests_per_minute INTEGER,

    timezone_name VARCHAR(100) NOT NULL DEFAULT 'Etc/UTC',

    policy_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',

    effective_from TIMESTAMPTZ,
    effective_until TIMESTAMPTZ,

    source_reference TEXT,
    policy_notes TEXT,

    approved_by VARCHAR(100),
    approved_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_source_availability_policy_version
        UNIQUE (source_id, policy_version),

    CONSTRAINT chk_source_policy_version
        CHECK (policy_version > 0),

    CONSTRAINT chk_source_policy_schedule_mode
        CHECK (
            schedule_mode IN (
                'ALWAYS',
                'MARKET_CALENDAR',
                'CUSTOM'
            )
        ),

    CONSTRAINT chk_source_policy_status
        CHECK (
            policy_status IN (
                'DRAFT',
                'APPROVED',
                'RETIRED'
            )
        ),

    CONSTRAINT chk_source_policy_intervals
        CHECK (
            polling_interval_seconds > 0
            AND request_timeout_seconds > 0
            AND freshness_warning_seconds > 0
            AND stale_threshold_seconds > freshness_warning_seconds
        ),

    CONSTRAINT chk_source_policy_rate_limit
        CHECK (
            max_requests_per_minute IS NULL
            OR max_requests_per_minute > 0
        ),

    CONSTRAINT chk_source_policy_effective_range
        CHECK (
            effective_until IS NULL
            OR effective_from IS NULL
            OR effective_until > effective_from
        ),

    CONSTRAINT chk_source_policy_approval
        CHECK (
            policy_status <> 'APPROVED'
            OR (
                approved_by IS NOT NULL
                AND approved_at IS NOT NULL
                AND effective_from IS NOT NULL
            )
        )
);

CREATE INDEX idx_source_availability_source_status
    ON evidence.source_availability_policies (
        source_id,
        policy_status
    );

CREATE INDEX idx_source_availability_effective
    ON evidence.source_availability_policies (
        effective_from,
        effective_until
    );

INSERT INTO evidence.source_availability_policies (
    source_id,
    policy_version,
    schedule_mode,
    polling_interval_seconds,
    request_timeout_seconds,
    freshness_warning_seconds,
    stale_threshold_seconds,
    max_requests_per_minute,
    timezone_name,
    policy_status,
    source_reference,
    policy_notes
)
SELECT
    s.source_id,
    1,
    'MARKET_CALENDAR',
    300,
    20,
    900,
    3600,
    NULL,
    'Etc/UTC',
    'DRAFT',
    'https://gold-api.com/',
    'Provisional GIS policy. Automatic ingestion must remain disabled until the relevant market calendar is approved. Thresholds require operational verification.'
FROM evidence.sources s
WHERE s.provider_name = 'Gold-API'
  AND s.dataset_name = 'XAU Spot Price'
  AND NOT EXISTS (
      SELECT 1
      FROM evidence.source_availability_policies p
      WHERE p.source_id = s.source_id
        AND p.policy_version = 1
  );

COMMIT;
