BEGIN;

CREATE TABLE market.market_calendars (
    calendar_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_code VARCHAR(50) NOT NULL UNIQUE,
    calendar_name VARCHAR(150) NOT NULL,
    market_type VARCHAR(20) NOT NULL,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_market_calendar_type
        CHECK (market_type IN ('OTC', 'FUTURES'))
);

CREATE TABLE market.calendar_versions (
    calendar_version_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_id UUID NOT NULL
        REFERENCES market.market_calendars(calendar_id)
        ON DELETE RESTRICT,
    version_number INTEGER NOT NULL,
    timezone_name VARCHAR(100) NOT NULL,
    version_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
    effective_from TIMESTAMPTZ,
    effective_until TIMESTAMPTZ,
    source_reference TEXT,
    change_reason TEXT,
    approved_by VARCHAR(100),
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_calendar_version
        UNIQUE (calendar_id, version_number),

    CONSTRAINT chk_calendar_version_number
        CHECK (version_number > 0),

    CONSTRAINT chk_calendar_version_status
        CHECK (
            version_status IN ('DRAFT', 'APPROVED', 'RETIRED')
        ),

    CONSTRAINT chk_calendar_effective_range
        CHECK (
            effective_until IS NULL
            OR effective_from IS NULL
            OR effective_until > effective_from
        ),

    CONSTRAINT chk_calendar_approval
        CHECK (
            version_status <> 'APPROVED'
            OR (
                approved_by IS NOT NULL
                AND approved_at IS NOT NULL
                AND effective_from IS NOT NULL
            )
        )
);

CREATE TABLE market.trading_sessions (
    session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_version_id UUID NOT NULL
        REFERENCES market.calendar_versions(calendar_version_id)
        ON DELETE RESTRICT,
    weekday SMALLINT NOT NULL,
    session_name VARCHAR(100) NOT NULL,
    open_time TIME NOT NULL,
    close_time TIME NOT NULL,
    crosses_midnight BOOLEAN NOT NULL DEFAULT FALSE,
    session_type VARCHAR(30) NOT NULL DEFAULT 'REGULAR',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_trading_session_weekday
        CHECK (weekday BETWEEN 1 AND 7),

    CONSTRAINT chk_trading_session_type
        CHECK (
            session_type IN (
                'REGULAR',
                'OVERNIGHT',
                'SPECIAL'
            )
        ),

    CONSTRAINT chk_trading_session_times
        CHECK (
            (crosses_midnight = FALSE AND close_time > open_time)
            OR
            (crosses_midnight = TRUE AND close_time < open_time)
        ),

    CONSTRAINT uq_calendar_weekday_session
        UNIQUE (
            calendar_version_id,
            weekday,
            session_name
        )
);

CREATE TABLE market.market_holidays (
    holiday_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_version_id UUID NOT NULL
        REFERENCES market.calendar_versions(calendar_version_id)
        ON DELETE RESTRICT,
    holiday_date DATE NOT NULL,
    holiday_name VARCHAR(150) NOT NULL,
    closure_type VARCHAR(20) NOT NULL DEFAULT 'FULL_DAY',
    source_reference TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_market_holiday_closure_type
        CHECK (
            closure_type IN (
                'FULL_DAY',
                'PARTIAL_DAY'
            )
        ),

    CONSTRAINT uq_calendar_holiday_date
        UNIQUE (calendar_version_id, holiday_date)
);

CREATE TABLE market.market_session_exceptions (
    exception_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_version_id UUID NOT NULL
        REFERENCES market.calendar_versions(calendar_version_id)
        ON DELETE RESTRICT,
    exception_date DATE NOT NULL,
    exception_type VARCHAR(30) NOT NULL,
    open_time TIME,
    close_time TIME,
    crosses_midnight BOOLEAN NOT NULL DEFAULT FALSE,
    exception_name VARCHAR(150) NOT NULL,
    source_reference TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_market_exception_type
        CHECK (
            exception_type IN (
                'FULL_CLOSURE',
                'LATE_OPEN',
                'EARLY_CLOSE',
                'CUSTOM_SESSION'
            )
        ),

    CONSTRAINT chk_market_exception_times
        CHECK (
            (
                exception_type = 'FULL_CLOSURE'
                AND open_time IS NULL
                AND close_time IS NULL
                AND crosses_midnight = FALSE
            )
            OR
            (
                exception_type <> 'FULL_CLOSURE'
                AND open_time IS NOT NULL
                AND close_time IS NOT NULL
                AND (
                    (crosses_midnight = FALSE AND close_time > open_time)
                    OR
                    (crosses_midnight = TRUE AND close_time < open_time)
                )
            )
        )
);

CREATE INDEX idx_calendar_versions_calendar_status
    ON market.calendar_versions (
        calendar_id,
        version_status
    );

CREATE INDEX idx_trading_sessions_version_weekday
    ON market.trading_sessions (
        calendar_version_id,
        weekday
    );

CREATE INDEX idx_market_holidays_version_date
    ON market.market_holidays (
        calendar_version_id,
        holiday_date
    );

CREATE INDEX idx_market_exceptions_version_date
    ON market.market_session_exceptions (
        calendar_version_id,
        exception_date
    );

INSERT INTO market.market_calendars (
    calendar_code,
    calendar_name,
    market_type,
    description
)
VALUES
(
    'XAUUSD_SPOT',
    'XAUUSD Spot Market Calendar',
    'OTC',
    'Independent trading calendar for XAUUSD spot data providers.'
),
(
    'COMEX_GC',
    'COMEX Gold Futures Calendar',
    'FUTURES',
    'Trading calendar for COMEX Gold Futures contracts.'
)
ON CONFLICT (calendar_code) DO NOTHING;

INSERT INTO market.calendar_versions (
    calendar_id,
    version_number,
    timezone_name,
    version_status,
    change_reason
)
SELECT
    c.calendar_id,
    1,
    CASE
        WHEN c.calendar_code = 'COMEX_GC'
            THEN 'America/Chicago'
        ELSE 'Etc/UTC'
    END,
    'DRAFT',
    'Initial calendar structure; trading sessions and holidays pending verification.'
FROM market.market_calendars c
WHERE c.calendar_code IN ('XAUUSD_SPOT', 'COMEX_GC')
  AND NOT EXISTS (
      SELECT 1
      FROM market.calendar_versions v
      WHERE v.calendar_id = c.calendar_id
        AND v.version_number = 1
  );

COMMIT;
