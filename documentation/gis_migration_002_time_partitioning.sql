-- GIS Migration 002
-- Purpose: Convert high-volume market event tables to monthly range partitioning.
-- PostgreSQL 17.x | Execute only after the existing verified backup.
-- The four target tables were verified empty before this migration.
--
-- IMPORTANT:
--   * UUIDs remain globally unique through system.record_registry.record_id (PK).
--   * Partitioned-table PKs include their partition timestamp, as PostgreSQL requires.
--   * The loader MUST call market.ensure_month_partition(table_name, event_time)
--     before inserting historical/future data. DEFAULT partitions are safety nets.
--   * Order-book tables are intentionally unchanged in this migration.

BEGIN;

SET LOCAL lock_timeout = '10s';
SET LOCAL statement_timeout = '5min';
SET LOCAL search_path = pg_catalog, public;

-- Preconditions: fail closed if any target table contains data or unexpected
-- registry rows exist. This migration is designed for the verified empty tables.
DO $$
BEGIN
    IF (SELECT COUNT(*) FROM market.candles) <> 0
       OR (SELECT COUNT(*) FROM market.ticks) <> 0
       OR (SELECT COUNT(*) FROM market.quotes) <> 0
       OR (SELECT COUNT(*) FROM market.trades) <> 0 THEN
        RAISE EXCEPTION 'Migration 002 aborted: one or more target market tables are not empty';
    END IF;

    IF EXISTS (
        SELECT 1 FROM system.record_registry
        WHERE entity_type IN ('market.candles','market.ticks','market.quotes','market.trades')
    ) THEN
        RAISE EXCEPTION 'Migration 002 aborted: registry already contains target market records';
    END IF;
END $$;

-- Registry remains the global UUID authority. Migration 001 already created
-- the unique (record_id, partition_key) index required by the composite FKs.

-- Drop the old candle-specific trigger before replacing the empty tables.
DROP TRIGGER IF EXISTS trg_register_candle_id ON market.candles;

-- These tables are verified empty. Recreate them as partitioned parents.
-- Existing child relationships to instruments and sources are retained.
DROP TABLE market.candles;
DROP TABLE market.ticks;
DROP TABLE market.quotes;
DROP TABLE market.trades;

CREATE TABLE market.candles (
    candle_id uuid NOT NULL DEFAULT gen_random_uuid(),
    instrument_id uuid NOT NULL REFERENCES market.instruments(instrument_id),
    source_id uuid NOT NULL REFERENCES evidence.sources(source_id),
    timeframe varchar(10) NOT NULL,
    open_time timestamptz NOT NULL,
    close_time timestamptz NOT NULL,
    open_price numeric(20,8) NOT NULL,
    high_price numeric(20,8) NOT NULL,
    low_price numeric(20,8) NOT NULL,
    close_price numeric(20,8) NOT NULL,
    volume numeric(24,8),
    price_type varchar(10) NOT NULL DEFAULT 'LAST',
    volume_type varchar(15) NOT NULL DEFAULT 'UNKNOWN',
    data_origin varchar(10) NOT NULL DEFAULT 'DIRECT',
    source_timeframe varchar(10),
    quality_status varchar(15) NOT NULL DEFAULT 'PENDING',
    revision_number integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT candles_pkey PRIMARY KEY (candle_id, open_time),
    CONSTRAINT uq_candle_identity UNIQUE
        (instrument_id, source_id, timeframe, open_time, price_type, revision_number),
    CONSTRAINT chk_candle_origin CHECK (data_origin IN ('DIRECT','DERIVED')),
    CONSTRAINT chk_candle_price_type CHECK (price_type IN ('BID','ASK','MID','LAST')),
    CONSTRAINT chk_candle_prices CHECK
        (high_price >= open_price AND high_price >= close_price
         AND low_price <= open_price AND low_price <= close_price
         AND high_price >= low_price),
    CONSTRAINT chk_candle_quality CHECK (quality_status IN ('PENDING','VALID','WARNING','REJECTED')),
    CONSTRAINT chk_candle_revision CHECK (revision_number > 0),
    CONSTRAINT chk_candle_time CHECK (close_time > open_time),
    CONSTRAINT chk_candle_timeframe CHECK
        (timeframe IN ('1m','5m','15m','30m','1h','4h','1D','1W','1M')),
    CONSTRAINT chk_candle_volume CHECK (volume IS NULL OR volume >= 0),
    CONSTRAINT chk_candle_volume_type CHECK (volume_type IN ('TRADED','TICK','REPORTED','UNKNOWN')),
    CONSTRAINT chk_derived_timeframe CHECK
        ((data_origin = 'DIRECT' AND source_timeframe IS NULL)
         OR (data_origin = 'DERIVED' AND source_timeframe IS NOT NULL))
) PARTITION BY RANGE (open_time);

CREATE TABLE market.ticks (
    tick_id uuid NOT NULL DEFAULT gen_random_uuid(),
    instrument_id uuid NOT NULL REFERENCES market.instruments(instrument_id),
    source_id uuid NOT NULL REFERENCES evidence.sources(source_id),
    event_time timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    bid_price numeric(20,8),
    ask_price numeric(20,8),
    last_price numeric(20,8),
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    last_size numeric(24,8),
    currency_code varchar(10) NOT NULL DEFAULT 'USD',
    tick_type varchar(15) NOT NULL DEFAULT 'QUOTE',
    quality_status varchar(15) NOT NULL DEFAULT 'PENDING',
    CONSTRAINT ticks_pkey PRIMARY KEY (tick_id, event_time),
    CONSTRAINT chk_tick_bid_ask CHECK (bid_price IS NULL OR ask_price IS NULL OR ask_price >= bid_price),
    CONSTRAINT chk_tick_has_price CHECK (bid_price IS NOT NULL OR ask_price IS NOT NULL OR last_price IS NOT NULL),
    CONSTRAINT chk_tick_prices CHECK
        ((bid_price IS NULL OR bid_price > 0)
         AND (ask_price IS NULL OR ask_price > 0)
         AND (last_price IS NULL OR last_price > 0)),
    CONSTRAINT chk_tick_quality CHECK (quality_status IN ('PENDING','VALID','WARNING','REJECTED')),
    CONSTRAINT chk_tick_sizes CHECK
        ((bid_size IS NULL OR bid_size >= 0)
         AND (ask_size IS NULL OR ask_size >= 0)
         AND (last_size IS NULL OR last_size >= 0)),
    CONSTRAINT chk_tick_type CHECK (tick_type IN ('QUOTE','TRADE','UPDATE'))
) PARTITION BY RANGE (event_time);

CREATE TABLE market.quotes (
    quote_id uuid NOT NULL DEFAULT gen_random_uuid(),
    instrument_id uuid NOT NULL REFERENCES market.instruments(instrument_id),
    source_id uuid NOT NULL REFERENCES evidence.sources(source_id),
    event_time timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    bid_price numeric(20,8) NOT NULL,
    ask_price numeric(20,8) NOT NULL,
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    spread numeric(20,8) GENERATED ALWAYS AS (ask_price - bid_price) STORED,
    currency_code varchar(10) NOT NULL DEFAULT 'USD',
    quality_status varchar(15) NOT NULL DEFAULT 'PENDING',
    CONSTRAINT quotes_pkey PRIMARY KEY (quote_id, event_time),
    CONSTRAINT chk_quote_prices CHECK (bid_price > 0 AND ask_price >= bid_price),
    CONSTRAINT chk_quote_quality CHECK (quality_status IN ('PENDING','VALID','WARNING','REJECTED')),
    CONSTRAINT chk_quote_sizes CHECK
        ((bid_size IS NULL OR bid_size >= 0) AND (ask_size IS NULL OR ask_size >= 0))
) PARTITION BY RANGE (event_time);

CREATE TABLE market.trades (
    trade_id uuid NOT NULL DEFAULT gen_random_uuid(),
    instrument_id uuid NOT NULL REFERENCES market.instruments(instrument_id),
    source_id uuid NOT NULL REFERENCES evidence.sources(source_id),
    provider_trade_id varchar(150),
    event_time timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    trade_price numeric(20,8) NOT NULL,
    trade_size numeric(24,8) NOT NULL,
    size_unit varchar(30) NOT NULL DEFAULT 'UNKNOWN',
    currency_code varchar(10) NOT NULL DEFAULT 'USD',
    trade_conditions text,
    quality_status varchar(15) NOT NULL DEFAULT 'PENDING',
    CONSTRAINT trades_pkey PRIMARY KEY (trade_id, event_time),
    CONSTRAINT chk_trade_price CHECK (trade_price > 0),
    CONSTRAINT chk_trade_quality CHECK (quality_status IN ('PENDING','VALID','WARNING','REJECTED')),
    CONSTRAINT chk_trade_size CHECK (trade_size > 0)
) PARTITION BY RANGE (event_time);

-- Global UUID registration triggers. A duplicate UUID anywhere in the GIS is rejected
-- by system.record_registry's primary key.
CREATE OR REPLACE FUNCTION system.register_partitioned_market_record()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_id uuid;
    v_partition_key timestamptz;
    v_entity_type text;
BEGIN
    v_entity_type := TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME;

    CASE TG_TABLE_NAME
        WHEN 'candles' THEN
            v_id := NEW.candle_id;
            v_partition_key := NEW.open_time;
        WHEN 'ticks' THEN
            v_id := NEW.tick_id;
            v_partition_key := NEW.event_time;
        WHEN 'quotes' THEN
            v_id := NEW.quote_id;
            v_partition_key := NEW.event_time;
        WHEN 'trades' THEN
            v_id := NEW.trade_id;
            v_partition_key := NEW.event_time;
        ELSE
            RAISE EXCEPTION 'Unsupported registry table: %', TG_TABLE_NAME;
    END CASE;

    INSERT INTO system.record_registry
        (record_id, entity_type, partition_key, schema_version)
    VALUES
        (v_id, v_entity_type, v_partition_key, 1);

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_register_candle_id
BEFORE INSERT ON market.candles
FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();

CREATE TRIGGER trg_register_tick_id
BEFORE INSERT ON market.ticks
FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();

CREATE TRIGGER trg_register_quote_id
BEFORE INSERT ON market.quotes
FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();

CREATE TRIGGER trg_register_trade_id
BEFORE INSERT ON market.trades
FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();

-- Registry-aware composite FKs.
ALTER TABLE market.candles
    ADD CONSTRAINT fk_candles_record_registry
    FOREIGN KEY (candle_id, open_time)
    REFERENCES system.record_registry(record_id, partition_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT;

ALTER TABLE market.ticks
    ADD CONSTRAINT fk_ticks_record_registry
    FOREIGN KEY (tick_id, event_time)
    REFERENCES system.record_registry(record_id, partition_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT;

ALTER TABLE market.quotes
    ADD CONSTRAINT fk_quotes_record_registry
    FOREIGN KEY (quote_id, event_time)
    REFERENCES system.record_registry(record_id, partition_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT;

ALTER TABLE market.trades
    ADD CONSTRAINT fk_trades_record_registry
    FOREIGN KEY (trade_id, event_time)
    REFERENCES system.record_registry(record_id, partition_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT;

-- Preserve GLOBAL provider trade-ID deduplication, which a partitioned UNIQUE
-- index on trades cannot guarantee unless the partition key is part of the key.
CREATE TABLE market.trade_provider_identity (
    source_id uuid NOT NULL REFERENCES evidence.sources(source_id),
    provider_trade_id varchar(150) NOT NULL,
    trade_id uuid NOT NULL,
    event_time timestamptz NOT NULL,
    registered_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT trade_provider_identity_pkey PRIMARY KEY (source_id, provider_trade_id),
    CONSTRAINT uq_trade_provider_identity_record UNIQUE (trade_id, event_time),
    CONSTRAINT fk_trade_provider_identity_trade
        FOREIGN KEY (trade_id, event_time)
        REFERENCES market.trades(trade_id, event_time)
        ON UPDATE RESTRICT ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION market.register_provider_trade_identity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.provider_trade_id IS NOT NULL THEN
        INSERT INTO market.trade_provider_identity
            (source_id, provider_trade_id, trade_id, event_time)
        VALUES
            (NEW.source_id, NEW.provider_trade_id, NEW.trade_id, NEW.event_time);
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_register_provider_trade_identity
AFTER INSERT ON market.trades
FOR EACH ROW EXECUTE FUNCTION market.register_provider_trade_identity();

-- Partition-local indexes are propagated to partitions created later.
CREATE INDEX idx_candles_instrument_time ON market.candles (instrument_id, open_time DESC);
CREATE INDEX idx_candles_source_time ON market.candles (source_id, open_time DESC);
CREATE INDEX idx_ticks_instrument_time ON market.ticks (instrument_id, event_time DESC);
CREATE INDEX idx_ticks_source_time ON market.ticks (source_id, event_time DESC);
CREATE INDEX idx_quotes_instrument_time ON market.quotes (instrument_id, event_time DESC);
CREATE INDEX idx_quotes_source_time ON market.quotes (source_id, event_time DESC);
CREATE INDEX idx_trades_instrument_time ON market.trades (instrument_id, event_time DESC);
CREATE INDEX idx_trades_source_time ON market.trades (source_id, event_time DESC);
-- Create monthly partitions on demand. The default partition prevents inserts from
-- failing if a caller misses pre-creation, but loaders should always call this helper
-- before inserting so records land in their intended month partition.
CREATE OR REPLACE FUNCTION market.ensure_month_partition(
    p_table_name text,
    p_event_time timestamptz
) RETURNS text
LANGUAGE plpgsql
AS $$
DECLARE
    v_parent text;
    v_partition text;
    v_month_start timestamptz;
    v_month_end timestamptz;
BEGIN
    IF p_table_name NOT IN ('candles','ticks','quotes','trades') THEN
        RAISE EXCEPTION 'Unsupported partitioned table: %', p_table_name;
    END IF;
    IF p_event_time IS NULL THEN
        RAISE EXCEPTION 'Partition timestamp cannot be NULL';
    END IF;

    v_parent := format('market.%I', p_table_name);
    v_month_start := date_trunc('month', p_event_time AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    v_month_end := (v_month_start AT TIME ZONE 'UTC' + interval '1 month') AT TIME ZONE 'UTC';
    v_partition := p_table_name || '_' || to_char(v_month_start AT TIME ZONE 'UTC', 'YYYYMM');

    EXECUTE format(
        'CREATE TABLE IF NOT EXISTS market.%I PARTITION OF %s FOR VALUES FROM (%L) TO (%L)',
        v_partition, v_parent, v_month_start, v_month_end
    );
    RETURN 'market.' || v_partition;
END;
$$;

-- Default partitions act as a safety net. Normal ingestion should pre-create a month
-- partition via ensure_month_partition() before inserting data for that month.
CREATE TABLE market.candles_default PARTITION OF market.candles DEFAULT;
CREATE TABLE market.ticks_default PARTITION OF market.ticks DEFAULT;
CREATE TABLE market.quotes_default PARTITION OF market.quotes DEFAULT;
CREATE TABLE market.trades_default PARTITION OF market.trades DEFAULT;

-- Create a current-month partition for each parent so the initial application path
-- can be tested immediately. Historical months are created on demand by the helper.
SELECT market.ensure_month_partition('candles', now());
SELECT market.ensure_month_partition('ticks', now());
SELECT market.ensure_month_partition('quotes', now());
SELECT market.ensure_month_partition('trades', now());

COMMENT ON FUNCTION market.ensure_month_partition(text, timestamptz) IS
'Create the UTC calendar-month partition for a partitioned market table before ingestion.';

COMMIT;
