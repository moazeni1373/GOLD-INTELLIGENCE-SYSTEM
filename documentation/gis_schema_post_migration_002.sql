--
-- PostgreSQL database dump
--

\restrict 4OUNlatZ4cfuC5yQlOz5TOnxvMOYN7SiLmb6S2aXgTDzYXunYurcayidwwAQ9E8

-- Dumped from database version 17.12
-- Dumped by pg_dump version 17.12

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: agents; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA agents;


--
-- Name: evidence; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA evidence;


--
-- Name: manual; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA manual;


--
-- Name: market; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA market;


--
-- Name: system; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA system;


--
-- Name: ensure_month_partition(text, timestamp with time zone); Type: FUNCTION; Schema: market; Owner: -
--

CREATE FUNCTION market.ensure_month_partition(p_table_name text, p_event_time timestamp with time zone) RETURNS text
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


--
-- Name: FUNCTION ensure_month_partition(p_table_name text, p_event_time timestamp with time zone); Type: COMMENT; Schema: market; Owner: -
--

COMMENT ON FUNCTION market.ensure_month_partition(p_table_name text, p_event_time timestamp with time zone) IS 'Create the UTC calendar-month partition for a partitioned market table before ingestion.';


--
-- Name: register_provider_trade_identity(); Type: FUNCTION; Schema: market; Owner: -
--

CREATE FUNCTION market.register_provider_trade_identity() RETURNS trigger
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


--
-- Name: register_candle_id(); Type: FUNCTION; Schema: system; Owner: -
--

CREATE FUNCTION system.register_candle_id() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    INSERT INTO system.record_registry
        (record_id, entity_type, partition_key, schema_version)
    VALUES
        (NEW.candle_id, 'market.candles', NEW.open_time, 1);
    RETURN NEW;
END;
$$;


--
-- Name: register_partitioned_market_record(); Type: FUNCTION; Schema: system; Owner: -
--

CREATE FUNCTION system.register_partitioned_market_record() RETURNS trigger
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


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: agent_output_evidence_links; Type: TABLE; Schema: agents; Owner: -
--

CREATE TABLE agents.agent_output_evidence_links (
    link_id uuid DEFAULT gen_random_uuid() NOT NULL,
    output_id uuid NOT NULL,
    evidence_id uuid NOT NULL,
    relationship_type character varying(20) DEFAULT 'REFERENCES'::character varying NOT NULL,
    relevance_score numeric(5,2),
    rationale text,
    linked_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_agent_output_evidence_relationship CHECK (((relationship_type)::text = ANY ((ARRAY['REFERENCES'::character varying, 'SUPPORTS'::character varying, 'CONTRADICTS'::character varying, 'CONTEXT'::character varying])::text[]))),
    CONSTRAINT chk_agent_output_evidence_relevance CHECK (((relevance_score IS NULL) OR ((relevance_score >= (0)::numeric) AND (relevance_score <= (100)::numeric))))
);


--
-- Name: agent_outputs; Type: TABLE; Schema: agents; Owner: -
--

CREATE TABLE agents.agent_outputs (
    output_id uuid DEFAULT gen_random_uuid() NOT NULL,
    run_id uuid NOT NULL,
    output_type character varying(30) NOT NULL,
    summary text NOT NULL,
    findings jsonb DEFAULT '[]'::jsonb NOT NULL,
    scenarios jsonb DEFAULT '[]'::jsonb NOT NULL,
    confidence_score numeric(5,2),
    limitations jsonb DEFAULT '[]'::jsonb NOT NULL,
    confirmation_conditions jsonb DEFAULT '[]'::jsonb NOT NULL,
    invalidation_conditions jsonb DEFAULT '[]'::jsonb NOT NULL,
    evidence_references jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_agent_output_confidence CHECK (((confidence_score IS NULL) OR ((confidence_score >= (0)::numeric) AND (confidence_score <= (100)::numeric)))),
    CONSTRAINT chk_agent_output_findings CHECK ((jsonb_typeof(findings) = 'array'::text)),
    CONSTRAINT chk_agent_output_scenarios CHECK ((jsonb_typeof(scenarios) = 'array'::text)),
    CONSTRAINT chk_agent_output_type CHECK (((output_type)::text = ANY ((ARRAY['ANALYSIS'::character varying, 'FORECAST'::character varying, 'ASSESSMENT'::character varying, 'REPORT'::character varying])::text[])))
);


--
-- Name: agent_runs; Type: TABLE; Schema: agents; Owner: -
--

CREATE TABLE agents.agent_runs (
    run_id uuid DEFAULT gen_random_uuid() NOT NULL,
    agent_name character varying(100) NOT NULL,
    agent_version character varying(50) NOT NULL,
    run_status character varying(20) DEFAULT 'QUEUED'::character varying NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    duration_ms bigint,
    error_message text,
    execution_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_agent_run_duration CHECK (((duration_ms IS NULL) OR (duration_ms >= 0))),
    CONSTRAINT chk_agent_run_status CHECK (((run_status)::text = ANY ((ARRAY['QUEUED'::character varying, 'RUNNING'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying, 'TIMEOUT'::character varying])::text[]))),
    CONSTRAINT chk_agent_run_times CHECK (((completed_at IS NULL) OR (started_at IS NULL) OR (completed_at >= started_at)))
);


--
-- Name: forecast_outcomes; Type: TABLE; Schema: agents; Owner: -
--

CREATE TABLE agents.forecast_outcomes (
    outcome_id uuid DEFAULT gen_random_uuid() NOT NULL,
    forecast_id uuid NOT NULL,
    actual_direction character varying(15),
    actual_price numeric(20,8),
    observed_at timestamp with time zone NOT NULL,
    price_error numeric(20,8),
    direction_correct boolean,
    outcome_notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_outcome_direction CHECK (((actual_direction IS NULL) OR ((actual_direction)::text = ANY ((ARRAY['BULLISH'::character varying, 'BEARISH'::character varying, 'NEUTRAL'::character varying])::text[])))),
    CONSTRAINT chk_outcome_price CHECK (((actual_price IS NULL) OR (actual_price > (0)::numeric)))
);


--
-- Name: forecast_records; Type: TABLE; Schema: agents; Owner: -
--

CREATE TABLE agents.forecast_records (
    forecast_id uuid DEFAULT gen_random_uuid() NOT NULL,
    run_id uuid NOT NULL,
    instrument_id uuid NOT NULL,
    forecast_type character varying(30) NOT NULL,
    direction character varying(15) NOT NULL,
    target_price numeric(20,8),
    target_time timestamp with time zone NOT NULL,
    confidence_score numeric(5,2),
    forecast_rationale text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_forecast_confidence CHECK (((confidence_score IS NULL) OR ((confidence_score >= (0)::numeric) AND (confidence_score <= (100)::numeric)))),
    CONSTRAINT chk_forecast_direction CHECK (((direction)::text = ANY ((ARRAY['BULLISH'::character varying, 'BEARISH'::character varying, 'NEUTRAL'::character varying])::text[]))),
    CONSTRAINT chk_forecast_target_price CHECK (((target_price IS NULL) OR (target_price > (0)::numeric))),
    CONSTRAINT chk_forecast_type CHECK (((forecast_type)::text = ANY ((ARRAY['PRICE'::character varying, 'DIRECTION'::character varying, 'RANGE'::character varying, 'EVENT'::character varying])::text[])))
);


--
-- Name: performance_evaluations; Type: TABLE; Schema: agents; Owner: -
--

CREATE TABLE agents.performance_evaluations (
    evaluation_id uuid DEFAULT gen_random_uuid() NOT NULL,
    agent_name character varying(100) NOT NULL,
    evaluation_period_start timestamp with time zone NOT NULL,
    evaluation_period_end timestamp with time zone NOT NULL,
    total_forecasts integer DEFAULT 0 NOT NULL,
    evaluated_forecasts integer DEFAULT 0 NOT NULL,
    direction_accuracy numeric(5,2),
    mean_absolute_error numeric(20,8),
    calibration_score numeric(5,2),
    evaluation_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    evaluated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_calibration_score CHECK (((calibration_score IS NULL) OR ((calibration_score >= (0)::numeric) AND (calibration_score <= (100)::numeric)))),
    CONSTRAINT chk_direction_accuracy CHECK (((direction_accuracy IS NULL) OR ((direction_accuracy >= (0)::numeric) AND (direction_accuracy <= (100)::numeric)))),
    CONSTRAINT chk_evaluation_counts CHECK (((total_forecasts >= 0) AND (evaluated_forecasts >= 0) AND (evaluated_forecasts <= total_forecasts))),
    CONSTRAINT chk_evaluation_period CHECK ((evaluation_period_end > evaluation_period_start))
);


--
-- Name: claim_evidence_links; Type: TABLE; Schema: evidence; Owner: -
--

CREATE TABLE evidence.claim_evidence_links (
    link_id uuid DEFAULT gen_random_uuid() NOT NULL,
    claim_id uuid NOT NULL,
    evidence_id uuid NOT NULL,
    relationship_type character varying(20) NOT NULL,
    direction character varying(20) DEFAULT 'NEUTRAL'::character varying NOT NULL,
    relevance_score numeric(5,2),
    confidence_score numeric(5,2),
    rationale text,
    linked_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_claim_evidence_confidence CHECK (((confidence_score IS NULL) OR ((confidence_score >= (0)::numeric) AND (confidence_score <= (100)::numeric)))),
    CONSTRAINT chk_claim_evidence_direction CHECK (((direction)::text = ANY ((ARRAY['SUPPORTS'::character varying, 'OPPOSES'::character varying, 'NEUTRAL'::character varying])::text[]))),
    CONSTRAINT chk_claim_evidence_relationship CHECK (((relationship_type)::text = ANY ((ARRAY['CONFIRMS'::character varying, 'CONTRADICTS'::character varying, 'COMPLEMENTS'::character varying, 'SHARES_SOURCE'::character varying])::text[]))),
    CONSTRAINT chk_claim_evidence_relevance CHECK (((relevance_score IS NULL) OR ((relevance_score >= (0)::numeric) AND (relevance_score <= (100)::numeric))))
);


--
-- Name: claims; Type: TABLE; Schema: evidence; Owner: -
--

CREATE TABLE evidence.claims (
    claim_id uuid DEFAULT gen_random_uuid() NOT NULL,
    claim_text text NOT NULL,
    claim_type character varying(30) DEFAULT 'FACTUAL'::character varying NOT NULL,
    claim_status character varying(30) DEFAULT 'UNREVIEWED'::character varying NOT NULL,
    extracted_at timestamp with time zone DEFAULT now() NOT NULL,
    extraction_method character varying(30) DEFAULT 'MANUAL'::character varying NOT NULL,
    confidence_score numeric(5,2),
    language_code character varying(10),
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_claim_confidence CHECK (((confidence_score IS NULL) OR ((confidence_score >= (0)::numeric) AND (confidence_score <= (100)::numeric)))),
    CONSTRAINT chk_claim_status CHECK (((claim_status)::text = ANY ((ARRAY['UNREVIEWED'::character varying, 'SUPPORTED'::character varying, 'DISPUTED'::character varying, 'REJECTED'::character varying, 'SUPERSEDED'::character varying])::text[]))),
    CONSTRAINT chk_claim_type CHECK (((claim_type)::text = ANY ((ARRAY['FACTUAL'::character varying, 'NUMERICAL'::character varying, 'CAUSAL'::character varying, 'PREDICTIVE'::character varying, 'INTERPRETIVE'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: evidence_items; Type: TABLE; Schema: evidence; Owner: -
--

CREATE TABLE evidence.evidence_items (
    evidence_id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid,
    evidence_type character varying(30) NOT NULL,
    title text NOT NULL,
    description text,
    original_uri text,
    storage_path text,
    content_hash character varying(64),
    published_at timestamp with time zone,
    observed_at timestamp with time zone,
    ingested_at timestamp with time zone DEFAULT now() NOT NULL,
    language_code character varying(10),
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_evidence_type CHECK (((evidence_type)::text = ANY ((ARRAY['DOCUMENT'::character varying, 'ARTICLE'::character varying, 'REPORT'::character varying, 'IMAGE'::character varying, 'VIDEO'::character varying, 'AUDIO'::character varying, 'API_DATA'::character varying, 'MANUAL_NOTE'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: source_reliability_history; Type: TABLE; Schema: evidence; Owner: -
--

CREATE TABLE evidence.source_reliability_history (
    history_id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid NOT NULL,
    reliability_score numeric(5,2) NOT NULL,
    valid_from timestamp with time zone NOT NULL,
    valid_until timestamp with time zone,
    assessment_method character varying(50) NOT NULL,
    assessment_reason text,
    assessed_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_history_reliability_score CHECK (((reliability_score >= (0)::numeric) AND (reliability_score <= (100)::numeric))),
    CONSTRAINT chk_history_validity CHECK (((valid_until IS NULL) OR (valid_until > valid_from)))
);


--
-- Name: sources; Type: TABLE; Schema: evidence; Owner: -
--

CREATE TABLE evidence.sources (
    source_id uuid DEFAULT gen_random_uuid() NOT NULL,
    provider_name character varying(150) NOT NULL,
    dataset_name character varying(150) NOT NULL,
    source_type character varying(30) NOT NULL,
    access_method character varying(30) NOT NULL,
    reliability_score numeric(5,2),
    license_status character varying(30) DEFAULT 'UNVERIFIED'::character varying NOT NULL,
    website_url text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_access_method CHECK (((access_method)::text = ANY ((ARRAY['REST_API'::character varying, 'WEBSOCKET'::character varying, 'FILE'::character varying, 'WEB'::character varying, 'MANUAL'::character varying, 'OTHER'::character varying])::text[]))),
    CONSTRAINT chk_license_status CHECK (((license_status)::text = ANY ((ARRAY['FREE_PUBLIC'::character varying, 'FREE_API_KEY'::character varying, 'FREEMIUM'::character varying, 'PAID_LICENSE'::character varying, 'MANUAL_IMPORT'::character varying, 'UNVERIFIED'::character varying])::text[]))),
    CONSTRAINT chk_reliability_score CHECK (((reliability_score IS NULL) OR ((reliability_score >= (0)::numeric) AND (reliability_score <= (100)::numeric)))),
    CONSTRAINT chk_source_type CHECK (((source_type)::text = ANY ((ARRAY['OFFICIAL'::character varying, 'GOVERNMENT'::character varying, 'COMMERCIAL'::character varying, 'NEWS'::character varying, 'RESEARCH'::character varying, 'MANUAL'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: review_history; Type: TABLE; Schema: manual; Owner: -
--

CREATE TABLE manual.review_history (
    review_id uuid DEFAULT gen_random_uuid() NOT NULL,
    submission_id uuid NOT NULL,
    previous_status character varying(30),
    new_status character varying(30) NOT NULL,
    reviewed_by character varying(100) NOT NULL,
    review_notes text,
    edited_content text,
    reviewed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_review_history_new_status CHECK (((new_status)::text = ANY ((ARRAY['PENDING_REVIEW'::character varying, 'APPROVED'::character varying, 'APPROVED_WITH_EDITS'::character varying, 'REJECTED'::character varying, 'NEEDS_MORE_INFORMATION'::character varying])::text[]))),
    CONSTRAINT chk_review_history_previous_status CHECK (((previous_status IS NULL) OR ((previous_status)::text = ANY ((ARRAY['PENDING_REVIEW'::character varying, 'APPROVED'::character varying, 'APPROVED_WITH_EDITS'::character varying, 'REJECTED'::character varying, 'NEEDS_MORE_INFORMATION'::character varying])::text[]))))
);


--
-- Name: submissions; Type: TABLE; Schema: manual; Owner: -
--

CREATE TABLE manual.submissions (
    submission_id uuid DEFAULT gen_random_uuid() NOT NULL,
    submission_type character varying(30) NOT NULL,
    title text,
    original_content text,
    original_uri text,
    storage_path text,
    content_hash character varying(64),
    submitted_by character varying(100) NOT NULL,
    submitted_at timestamp with time zone DEFAULT now() NOT NULL,
    review_status character varying(30) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    reviewed_by character varying(100),
    reviewed_at timestamp with time zone,
    review_notes text,
    edited_content text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_manual_review_fields CHECK ((((review_status)::text = 'PENDING_REVIEW'::text) OR ((reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL)))),
    CONSTRAINT chk_manual_review_status CHECK (((review_status)::text = ANY ((ARRAY['PENDING_REVIEW'::character varying, 'APPROVED'::character varying, 'APPROVED_WITH_EDITS'::character varying, 'REJECTED'::character varying, 'NEEDS_MORE_INFORMATION'::character varying])::text[]))),
    CONSTRAINT chk_manual_submission_type CHECK (((submission_type)::text = ANY ((ARRAY['TEXT'::character varying, 'URL'::character varying, 'PDF'::character varying, 'IMAGE'::character varying, 'SPREADSHEET'::character varying, 'AUDIO'::character varying, 'VIDEO'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: asset_instrument_relationships; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.asset_instrument_relationships (
    relationship_id uuid DEFAULT gen_random_uuid() NOT NULL,
    asset_id uuid NOT NULL,
    instrument_id uuid NOT NULL,
    relationship_type character varying(30) DEFAULT 'UNDERLYING'::character varying NOT NULL,
    valid_from timestamp with time zone,
    valid_to timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_relationship_dates CHECK (((valid_to IS NULL) OR (valid_from IS NULL) OR (valid_to > valid_from))),
    CONSTRAINT chk_relationship_type CHECK (((relationship_type)::text = ANY ((ARRAY['UNDERLYING'::character varying, 'QUOTE_CURRENCY'::character varying, 'TRACKS'::character varying, 'RELATED'::character varying])::text[])))
);


--
-- Name: assets; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.assets (
    asset_id uuid DEFAULT gen_random_uuid() NOT NULL,
    symbol character varying(30) NOT NULL,
    name character varying(100) NOT NULL,
    asset_class character varying(30) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_asset_class CHECK (((asset_class)::text = ANY ((ARRAY['COMMODITY'::character varying, 'CURRENCY'::character varying, 'INDEX'::character varying, 'BOND'::character varying, 'CRYPTO'::character varying, 'EQUITY'::character varying])::text[])))
);


--
-- Name: candles; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.candles (
    candle_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    timeframe character varying(10) NOT NULL,
    open_time timestamp with time zone NOT NULL,
    close_time timestamp with time zone NOT NULL,
    open_price numeric(20,8) NOT NULL,
    high_price numeric(20,8) NOT NULL,
    low_price numeric(20,8) NOT NULL,
    close_price numeric(20,8) NOT NULL,
    volume numeric(24,8),
    price_type character varying(10) DEFAULT 'LAST'::character varying NOT NULL,
    volume_type character varying(15) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    data_origin character varying(10) DEFAULT 'DIRECT'::character varying NOT NULL,
    source_timeframe character varying(10),
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    revision_number integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_candle_origin CHECK (((data_origin)::text = ANY ((ARRAY['DIRECT'::character varying, 'DERIVED'::character varying])::text[]))),
    CONSTRAINT chk_candle_price_type CHECK (((price_type)::text = ANY ((ARRAY['BID'::character varying, 'ASK'::character varying, 'MID'::character varying, 'LAST'::character varying])::text[]))),
    CONSTRAINT chk_candle_prices CHECK (((high_price >= open_price) AND (high_price >= close_price) AND (low_price <= open_price) AND (low_price <= close_price) AND (high_price >= low_price))),
    CONSTRAINT chk_candle_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_candle_revision CHECK ((revision_number > 0)),
    CONSTRAINT chk_candle_time CHECK ((close_time > open_time)),
    CONSTRAINT chk_candle_timeframe CHECK (((timeframe)::text = ANY ((ARRAY['1m'::character varying, '5m'::character varying, '15m'::character varying, '30m'::character varying, '1h'::character varying, '4h'::character varying, '1D'::character varying, '1W'::character varying, '1M'::character varying])::text[]))),
    CONSTRAINT chk_candle_volume CHECK (((volume IS NULL) OR (volume >= (0)::numeric))),
    CONSTRAINT chk_candle_volume_type CHECK (((volume_type)::text = ANY ((ARRAY['TRADED'::character varying, 'TICK'::character varying, 'REPORTED'::character varying, 'UNKNOWN'::character varying])::text[]))),
    CONSTRAINT chk_derived_timeframe CHECK (((((data_origin)::text = 'DIRECT'::text) AND (source_timeframe IS NULL)) OR (((data_origin)::text = 'DERIVED'::text) AND (source_timeframe IS NOT NULL))))
)
PARTITION BY RANGE (open_time);


--
-- Name: candles_202612; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.candles_202612 (
    candle_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    timeframe character varying(10) NOT NULL,
    open_time timestamp with time zone NOT NULL,
    close_time timestamp with time zone NOT NULL,
    open_price numeric(20,8) NOT NULL,
    high_price numeric(20,8) NOT NULL,
    low_price numeric(20,8) NOT NULL,
    close_price numeric(20,8) NOT NULL,
    volume numeric(24,8),
    price_type character varying(10) DEFAULT 'LAST'::character varying NOT NULL,
    volume_type character varying(15) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    data_origin character varying(10) DEFAULT 'DIRECT'::character varying NOT NULL,
    source_timeframe character varying(10),
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    revision_number integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_candle_origin CHECK (((data_origin)::text = ANY ((ARRAY['DIRECT'::character varying, 'DERIVED'::character varying])::text[]))),
    CONSTRAINT chk_candle_price_type CHECK (((price_type)::text = ANY ((ARRAY['BID'::character varying, 'ASK'::character varying, 'MID'::character varying, 'LAST'::character varying])::text[]))),
    CONSTRAINT chk_candle_prices CHECK (((high_price >= open_price) AND (high_price >= close_price) AND (low_price <= open_price) AND (low_price <= close_price) AND (high_price >= low_price))),
    CONSTRAINT chk_candle_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_candle_revision CHECK ((revision_number > 0)),
    CONSTRAINT chk_candle_time CHECK ((close_time > open_time)),
    CONSTRAINT chk_candle_timeframe CHECK (((timeframe)::text = ANY ((ARRAY['1m'::character varying, '5m'::character varying, '15m'::character varying, '30m'::character varying, '1h'::character varying, '4h'::character varying, '1D'::character varying, '1W'::character varying, '1M'::character varying])::text[]))),
    CONSTRAINT chk_candle_volume CHECK (((volume IS NULL) OR (volume >= (0)::numeric))),
    CONSTRAINT chk_candle_volume_type CHECK (((volume_type)::text = ANY ((ARRAY['TRADED'::character varying, 'TICK'::character varying, 'REPORTED'::character varying, 'UNKNOWN'::character varying])::text[]))),
    CONSTRAINT chk_derived_timeframe CHECK (((((data_origin)::text = 'DIRECT'::text) AND (source_timeframe IS NULL)) OR (((data_origin)::text = 'DERIVED'::text) AND (source_timeframe IS NOT NULL))))
);


--
-- Name: candles_default; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.candles_default (
    candle_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    timeframe character varying(10) NOT NULL,
    open_time timestamp with time zone NOT NULL,
    close_time timestamp with time zone NOT NULL,
    open_price numeric(20,8) NOT NULL,
    high_price numeric(20,8) NOT NULL,
    low_price numeric(20,8) NOT NULL,
    close_price numeric(20,8) NOT NULL,
    volume numeric(24,8),
    price_type character varying(10) DEFAULT 'LAST'::character varying NOT NULL,
    volume_type character varying(15) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    data_origin character varying(10) DEFAULT 'DIRECT'::character varying NOT NULL,
    source_timeframe character varying(10),
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    revision_number integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_candle_origin CHECK (((data_origin)::text = ANY ((ARRAY['DIRECT'::character varying, 'DERIVED'::character varying])::text[]))),
    CONSTRAINT chk_candle_price_type CHECK (((price_type)::text = ANY ((ARRAY['BID'::character varying, 'ASK'::character varying, 'MID'::character varying, 'LAST'::character varying])::text[]))),
    CONSTRAINT chk_candle_prices CHECK (((high_price >= open_price) AND (high_price >= close_price) AND (low_price <= open_price) AND (low_price <= close_price) AND (high_price >= low_price))),
    CONSTRAINT chk_candle_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_candle_revision CHECK ((revision_number > 0)),
    CONSTRAINT chk_candle_time CHECK ((close_time > open_time)),
    CONSTRAINT chk_candle_timeframe CHECK (((timeframe)::text = ANY ((ARRAY['1m'::character varying, '5m'::character varying, '15m'::character varying, '30m'::character varying, '1h'::character varying, '4h'::character varying, '1D'::character varying, '1W'::character varying, '1M'::character varying])::text[]))),
    CONSTRAINT chk_candle_volume CHECK (((volume IS NULL) OR (volume >= (0)::numeric))),
    CONSTRAINT chk_candle_volume_type CHECK (((volume_type)::text = ANY ((ARRAY['TRADED'::character varying, 'TICK'::character varying, 'REPORTED'::character varying, 'UNKNOWN'::character varying])::text[]))),
    CONSTRAINT chk_derived_timeframe CHECK (((((data_origin)::text = 'DIRECT'::text) AND (source_timeframe IS NULL)) OR (((data_origin)::text = 'DERIVED'::text) AND (source_timeframe IS NOT NULL))))
);


--
-- Name: instruments; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.instruments (
    instrument_id uuid DEFAULT gen_random_uuid() NOT NULL,
    symbol character varying(50) NOT NULL,
    name character varying(150) NOT NULL,
    instrument_type character varying(20) NOT NULL,
    exchange_code character varying(30),
    market_name character varying(100),
    quote_currency character varying(10),
    market_timezone character varying(50),
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_instrument_type CHECK (((instrument_type)::text = ANY ((ARRAY['SPOT'::character varying, 'FUTURE'::character varying, 'OPTION'::character varying, 'ETF'::character varying, 'INDEX'::character varying, 'FX'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: order_book_levels; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.order_book_levels (
    level_id uuid DEFAULT gen_random_uuid() NOT NULL,
    snapshot_id uuid NOT NULL,
    side character varying(4) NOT NULL,
    level_number integer NOT NULL,
    price numeric(20,8) NOT NULL,
    size numeric(24,8) NOT NULL,
    size_unit character varying(30) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_order_book_level_number CHECK ((level_number > 0)),
    CONSTRAINT chk_order_book_price CHECK ((price > (0)::numeric)),
    CONSTRAINT chk_order_book_side CHECK (((side)::text = ANY ((ARRAY['BID'::character varying, 'ASK'::character varying])::text[]))),
    CONSTRAINT chk_order_book_size CHECK ((size >= (0)::numeric))
);


--
-- Name: order_book_snapshots; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.order_book_snapshots (
    snapshot_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    sequence_number bigint,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_order_book_sequence CHECK (((sequence_number IS NULL) OR (sequence_number >= 0))),
    CONSTRAINT chk_order_book_snapshot_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[])))
);


--
-- Name: quotes; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.quotes (
    quote_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    bid_price numeric(20,8) NOT NULL,
    ask_price numeric(20,8) NOT NULL,
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    spread numeric(20,8) GENERATED ALWAYS AS ((ask_price - bid_price)) STORED,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_quote_prices CHECK (((bid_price > (0)::numeric) AND (ask_price >= bid_price))),
    CONSTRAINT chk_quote_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_quote_sizes CHECK ((((bid_size IS NULL) OR (bid_size >= (0)::numeric)) AND ((ask_size IS NULL) OR (ask_size >= (0)::numeric))))
)
PARTITION BY RANGE (event_time);


--
-- Name: quotes_202612; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.quotes_202612 (
    quote_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    bid_price numeric(20,8) NOT NULL,
    ask_price numeric(20,8) NOT NULL,
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    spread numeric(20,8) GENERATED ALWAYS AS ((ask_price - bid_price)) STORED,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_quote_prices CHECK (((bid_price > (0)::numeric) AND (ask_price >= bid_price))),
    CONSTRAINT chk_quote_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_quote_sizes CHECK ((((bid_size IS NULL) OR (bid_size >= (0)::numeric)) AND ((ask_size IS NULL) OR (ask_size >= (0)::numeric))))
);


--
-- Name: quotes_default; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.quotes_default (
    quote_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    bid_price numeric(20,8) NOT NULL,
    ask_price numeric(20,8) NOT NULL,
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    spread numeric(20,8) GENERATED ALWAYS AS ((ask_price - bid_price)) STORED,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_quote_prices CHECK (((bid_price > (0)::numeric) AND (ask_price >= bid_price))),
    CONSTRAINT chk_quote_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_quote_sizes CHECK ((((bid_size IS NULL) OR (bid_size >= (0)::numeric)) AND ((ask_size IS NULL) OR (ask_size >= (0)::numeric))))
);


--
-- Name: ticks; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.ticks (
    tick_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    bid_price numeric(20,8),
    ask_price numeric(20,8),
    last_price numeric(20,8),
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    last_size numeric(24,8),
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    tick_type character varying(15) DEFAULT 'QUOTE'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_tick_bid_ask CHECK (((bid_price IS NULL) OR (ask_price IS NULL) OR (ask_price >= bid_price))),
    CONSTRAINT chk_tick_has_price CHECK (((bid_price IS NOT NULL) OR (ask_price IS NOT NULL) OR (last_price IS NOT NULL))),
    CONSTRAINT chk_tick_prices CHECK ((((bid_price IS NULL) OR (bid_price > (0)::numeric)) AND ((ask_price IS NULL) OR (ask_price > (0)::numeric)) AND ((last_price IS NULL) OR (last_price > (0)::numeric)))),
    CONSTRAINT chk_tick_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_tick_sizes CHECK ((((bid_size IS NULL) OR (bid_size >= (0)::numeric)) AND ((ask_size IS NULL) OR (ask_size >= (0)::numeric)) AND ((last_size IS NULL) OR (last_size >= (0)::numeric)))),
    CONSTRAINT chk_tick_type CHECK (((tick_type)::text = ANY ((ARRAY['QUOTE'::character varying, 'TRADE'::character varying, 'UPDATE'::character varying])::text[])))
)
PARTITION BY RANGE (event_time);


--
-- Name: ticks_202612; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.ticks_202612 (
    tick_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    bid_price numeric(20,8),
    ask_price numeric(20,8),
    last_price numeric(20,8),
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    last_size numeric(24,8),
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    tick_type character varying(15) DEFAULT 'QUOTE'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_tick_bid_ask CHECK (((bid_price IS NULL) OR (ask_price IS NULL) OR (ask_price >= bid_price))),
    CONSTRAINT chk_tick_has_price CHECK (((bid_price IS NOT NULL) OR (ask_price IS NOT NULL) OR (last_price IS NOT NULL))),
    CONSTRAINT chk_tick_prices CHECK ((((bid_price IS NULL) OR (bid_price > (0)::numeric)) AND ((ask_price IS NULL) OR (ask_price > (0)::numeric)) AND ((last_price IS NULL) OR (last_price > (0)::numeric)))),
    CONSTRAINT chk_tick_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_tick_sizes CHECK ((((bid_size IS NULL) OR (bid_size >= (0)::numeric)) AND ((ask_size IS NULL) OR (ask_size >= (0)::numeric)) AND ((last_size IS NULL) OR (last_size >= (0)::numeric)))),
    CONSTRAINT chk_tick_type CHECK (((tick_type)::text = ANY ((ARRAY['QUOTE'::character varying, 'TRADE'::character varying, 'UPDATE'::character varying])::text[])))
);


--
-- Name: ticks_default; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.ticks_default (
    tick_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    bid_price numeric(20,8),
    ask_price numeric(20,8),
    last_price numeric(20,8),
    bid_size numeric(24,8),
    ask_size numeric(24,8),
    last_size numeric(24,8),
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    tick_type character varying(15) DEFAULT 'QUOTE'::character varying NOT NULL,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_tick_bid_ask CHECK (((bid_price IS NULL) OR (ask_price IS NULL) OR (ask_price >= bid_price))),
    CONSTRAINT chk_tick_has_price CHECK (((bid_price IS NOT NULL) OR (ask_price IS NOT NULL) OR (last_price IS NOT NULL))),
    CONSTRAINT chk_tick_prices CHECK ((((bid_price IS NULL) OR (bid_price > (0)::numeric)) AND ((ask_price IS NULL) OR (ask_price > (0)::numeric)) AND ((last_price IS NULL) OR (last_price > (0)::numeric)))),
    CONSTRAINT chk_tick_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_tick_sizes CHECK ((((bid_size IS NULL) OR (bid_size >= (0)::numeric)) AND ((ask_size IS NULL) OR (ask_size >= (0)::numeric)) AND ((last_size IS NULL) OR (last_size >= (0)::numeric)))),
    CONSTRAINT chk_tick_type CHECK (((tick_type)::text = ANY ((ARRAY['QUOTE'::character varying, 'TRADE'::character varying, 'UPDATE'::character varying])::text[])))
);


--
-- Name: trade_provider_identity; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.trade_provider_identity (
    source_id uuid NOT NULL,
    provider_trade_id character varying(150) NOT NULL,
    trade_id uuid NOT NULL,
    event_time timestamp with time zone NOT NULL,
    registered_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: trades; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.trades (
    trade_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    provider_trade_id character varying(150),
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    trade_price numeric(20,8) NOT NULL,
    trade_size numeric(24,8) NOT NULL,
    size_unit character varying(30) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    trade_conditions text,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_trade_price CHECK ((trade_price > (0)::numeric)),
    CONSTRAINT chk_trade_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_trade_size CHECK ((trade_size > (0)::numeric))
)
PARTITION BY RANGE (event_time);


--
-- Name: trades_202612; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.trades_202612 (
    trade_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    provider_trade_id character varying(150),
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    trade_price numeric(20,8) NOT NULL,
    trade_size numeric(24,8) NOT NULL,
    size_unit character varying(30) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    trade_conditions text,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_trade_price CHECK ((trade_price > (0)::numeric)),
    CONSTRAINT chk_trade_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_trade_size CHECK ((trade_size > (0)::numeric))
);


--
-- Name: trades_default; Type: TABLE; Schema: market; Owner: -
--

CREATE TABLE market.trades_default (
    trade_id uuid DEFAULT gen_random_uuid() NOT NULL,
    instrument_id uuid NOT NULL,
    source_id uuid NOT NULL,
    provider_trade_id character varying(150),
    event_time timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    trade_price numeric(20,8) NOT NULL,
    trade_size numeric(24,8) NOT NULL,
    size_unit character varying(30) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    currency_code character varying(10) DEFAULT 'USD'::character varying NOT NULL,
    trade_conditions text,
    quality_status character varying(15) DEFAULT 'PENDING'::character varying NOT NULL,
    CONSTRAINT chk_trade_price CHECK ((trade_price > (0)::numeric)),
    CONSTRAINT chk_trade_quality CHECK (((quality_status)::text = ANY ((ARRAY['PENDING'::character varying, 'VALID'::character varying, 'WARNING'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT chk_trade_size CHECK ((trade_size > (0)::numeric))
);


--
-- Name: audit_log; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.audit_log (
    audit_id uuid DEFAULT gen_random_uuid() NOT NULL,
    event_time timestamp with time zone DEFAULT now() NOT NULL,
    actor_type character varying(20) NOT NULL,
    actor_id character varying(150),
    action character varying(100) NOT NULL,
    entity_type character varying(100) NOT NULL,
    entity_id character varying(150),
    old_values jsonb,
    new_values jsonb,
    source_ip inet,
    correlation_id uuid,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT chk_audit_actor_type CHECK (((actor_type)::text = ANY ((ARRAY['USER'::character varying, 'AGENT'::character varying, 'SERVICE'::character varying, 'SYSTEM'::character varying])::text[])))
);


--
-- Name: data_quality_results; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.data_quality_results (
    quality_result_id uuid DEFAULT gen_random_uuid() NOT NULL,
    ingestion_run_id uuid,
    source_id uuid NOT NULL,
    entity_type character varying(100) NOT NULL,
    evaluation_time timestamp with time zone DEFAULT now() NOT NULL,
    completeness_score numeric(5,2),
    timeliness_score numeric(5,2),
    consistency_score numeric(5,2),
    source_reliability_score numeric(5,2),
    validation_score numeric(5,2),
    overall_quality_score numeric(5,2),
    quality_band character varying(15),
    evaluation_details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT chk_quality_band CHECK (((quality_band IS NULL) OR ((quality_band)::text = ANY ((ARRAY['EXCELLENT'::character varying, 'GOOD'::character varying, 'MODERATE'::character varying, 'POOR'::character varying, 'CRITICAL'::character varying])::text[])))),
    CONSTRAINT chk_quality_scores CHECK ((((completeness_score IS NULL) OR ((completeness_score >= (0)::numeric) AND (completeness_score <= (100)::numeric))) AND ((timeliness_score IS NULL) OR ((timeliness_score >= (0)::numeric) AND (timeliness_score <= (100)::numeric))) AND ((consistency_score IS NULL) OR ((consistency_score >= (0)::numeric) AND (consistency_score <= (100)::numeric))) AND ((source_reliability_score IS NULL) OR ((source_reliability_score >= (0)::numeric) AND (source_reliability_score <= (100)::numeric))) AND ((validation_score IS NULL) OR ((validation_score >= (0)::numeric) AND (validation_score <= (100)::numeric))) AND ((overall_quality_score IS NULL) OR ((overall_quality_score >= (0)::numeric) AND (overall_quality_score <= (100)::numeric)))))
);


--
-- Name: ingestion_runs; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.ingestion_runs (
    ingestion_run_id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid NOT NULL,
    operation_type character varying(30) NOT NULL,
    run_status character varying(20) DEFAULT 'QUEUED'::character varying NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    records_received bigint DEFAULT 0 NOT NULL,
    records_inserted bigint DEFAULT 0 NOT NULL,
    records_updated bigint DEFAULT 0 NOT NULL,
    records_rejected bigint DEFAULT 0 NOT NULL,
    error_count bigint DEFAULT 0 NOT NULL,
    error_summary text,
    execution_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_ingestion_counts CHECK (((records_received >= 0) AND (records_inserted >= 0) AND (records_updated >= 0) AND (records_rejected >= 0) AND (error_count >= 0))),
    CONSTRAINT chk_ingestion_operation CHECK (((operation_type)::text = ANY ((ARRAY['INITIAL_LOAD'::character varying, 'INCREMENTAL'::character varying, 'BACKFILL'::character varying, 'REVISION'::character varying, 'MANUAL_IMPORT'::character varying])::text[]))),
    CONSTRAINT chk_ingestion_status CHECK (((run_status)::text = ANY ((ARRAY['QUEUED'::character varying, 'RUNNING'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying, 'PARTIAL'::character varying, 'CANCELLED'::character varying])::text[]))),
    CONSTRAINT chk_ingestion_times CHECK (((completed_at IS NULL) OR (started_at IS NULL) OR (completed_at >= started_at)))
);


--
-- Name: record_registry; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.record_registry (
    record_id uuid NOT NULL,
    entity_type character varying(50) NOT NULL,
    registered_at timestamp with time zone DEFAULT now() NOT NULL,
    partition_key timestamp with time zone NOT NULL,
    schema_version integer DEFAULT 1 NOT NULL,
    CONSTRAINT chk_record_registry_schema_version CHECK ((schema_version > 0))
);


--
-- Name: source_health; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.source_health (
    health_id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid NOT NULL,
    health_status character varying(20) NOT NULL,
    checked_at timestamp with time zone DEFAULT now() NOT NULL,
    response_time_ms integer,
    consecutive_failures integer DEFAULT 0 NOT NULL,
    last_success_at timestamp with time zone,
    last_error text,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT chk_source_health_failures CHECK ((consecutive_failures >= 0)),
    CONSTRAINT chk_source_health_response_time CHECK (((response_time_ms IS NULL) OR (response_time_ms >= 0))),
    CONSTRAINT chk_source_health_status CHECK (((health_status)::text = ANY ((ARRAY['HEALTHY'::character varying, 'DEGRADED'::character varying, 'UNAVAILABLE'::character varying, 'UNKNOWN'::character varying])::text[])))
);


--
-- Name: system_alerts; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.system_alerts (
    alert_id uuid DEFAULT gen_random_uuid() NOT NULL,
    alert_type character varying(50) NOT NULL,
    severity character varying(15) NOT NULL,
    alert_status character varying(20) DEFAULT 'OPEN'::character varying NOT NULL,
    title character varying(200) NOT NULL,
    description text,
    entity_type character varying(100),
    entity_id character varying(150),
    triggered_at timestamp with time zone DEFAULT now() NOT NULL,
    acknowledged_by character varying(100),
    acknowledged_at timestamp with time zone,
    resolved_at timestamp with time zone,
    resolution_notes text,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT chk_alert_severity CHECK (((severity)::text = ANY ((ARRAY['INFO'::character varying, 'WARNING'::character varying, 'ERROR'::character varying, 'CRITICAL'::character varying])::text[]))),
    CONSTRAINT chk_alert_status CHECK (((alert_status)::text = ANY ((ARRAY['OPEN'::character varying, 'ACKNOWLEDGED'::character varying, 'RESOLVED'::character varying, 'CLOSED'::character varying])::text[])))
);


--
-- Name: validation_failures; Type: TABLE; Schema: system; Owner: -
--

CREATE TABLE system.validation_failures (
    failure_id uuid DEFAULT gen_random_uuid() NOT NULL,
    ingestion_run_id uuid,
    entity_type character varying(100) NOT NULL,
    record_id uuid,
    rule_code character varying(100) NOT NULL,
    severity character varying(15) DEFAULT 'ERROR'::character varying NOT NULL,
    failure_message text NOT NULL,
    field_name character varying(100),
    rejected_value jsonb,
    detected_at timestamp with time zone DEFAULT now() NOT NULL,
    resolution_status character varying(20) DEFAULT 'OPEN'::character varying NOT NULL,
    resolved_at timestamp with time zone,
    resolution_notes text,
    partition_key timestamp with time zone,
    CONSTRAINT chk_validation_resolution CHECK (((resolution_status)::text = ANY ((ARRAY['OPEN'::character varying, 'RESOLVED'::character varying, 'IGNORED'::character varying])::text[]))),
    CONSTRAINT chk_validation_severity CHECK (((severity)::text = ANY ((ARRAY['INFO'::character varying, 'WARNING'::character varying, 'ERROR'::character varying, 'CRITICAL'::character varying])::text[])))
);


--
-- Name: candles_202612; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles ATTACH PARTITION market.candles_202612 FOR VALUES FROM ('2026-12-01 01:00:00+01') TO ('2027-01-01 01:00:00+01');


--
-- Name: candles_default; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles ATTACH PARTITION market.candles_default DEFAULT;


--
-- Name: quotes_202612; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.quotes ATTACH PARTITION market.quotes_202612 FOR VALUES FROM ('2026-12-01 01:00:00+01') TO ('2027-01-01 01:00:00+01');


--
-- Name: quotes_default; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.quotes ATTACH PARTITION market.quotes_default DEFAULT;


--
-- Name: ticks_202612; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.ticks ATTACH PARTITION market.ticks_202612 FOR VALUES FROM ('2026-12-01 01:00:00+01') TO ('2027-01-01 01:00:00+01');


--
-- Name: ticks_default; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.ticks ATTACH PARTITION market.ticks_default DEFAULT;


--
-- Name: trades_202612; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trades ATTACH PARTITION market.trades_202612 FOR VALUES FROM ('2026-12-01 01:00:00+01') TO ('2027-01-01 01:00:00+01');


--
-- Name: trades_default; Type: TABLE ATTACH; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trades ATTACH PARTITION market.trades_default DEFAULT;


--
-- Name: agent_output_evidence_links agent_output_evidence_links_pkey; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_output_evidence_links
    ADD CONSTRAINT agent_output_evidence_links_pkey PRIMARY KEY (link_id);


--
-- Name: agent_outputs agent_outputs_pkey; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_outputs
    ADD CONSTRAINT agent_outputs_pkey PRIMARY KEY (output_id);


--
-- Name: agent_runs agent_runs_pkey; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_runs
    ADD CONSTRAINT agent_runs_pkey PRIMARY KEY (run_id);


--
-- Name: forecast_outcomes forecast_outcomes_pkey; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.forecast_outcomes
    ADD CONSTRAINT forecast_outcomes_pkey PRIMARY KEY (outcome_id);


--
-- Name: forecast_records forecast_records_pkey; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.forecast_records
    ADD CONSTRAINT forecast_records_pkey PRIMARY KEY (forecast_id);


--
-- Name: performance_evaluations performance_evaluations_pkey; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.performance_evaluations
    ADD CONSTRAINT performance_evaluations_pkey PRIMARY KEY (evaluation_id);


--
-- Name: agent_output_evidence_links uq_agent_output_evidence_relationship; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_output_evidence_links
    ADD CONSTRAINT uq_agent_output_evidence_relationship UNIQUE (output_id, evidence_id, relationship_type);


--
-- Name: forecast_outcomes uq_forecast_outcome; Type: CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.forecast_outcomes
    ADD CONSTRAINT uq_forecast_outcome UNIQUE (forecast_id);


--
-- Name: claim_evidence_links claim_evidence_links_pkey; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.claim_evidence_links
    ADD CONSTRAINT claim_evidence_links_pkey PRIMARY KEY (link_id);


--
-- Name: claims claims_pkey; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.claims
    ADD CONSTRAINT claims_pkey PRIMARY KEY (claim_id);


--
-- Name: evidence_items evidence_items_pkey; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.evidence_items
    ADD CONSTRAINT evidence_items_pkey PRIMARY KEY (evidence_id);


--
-- Name: source_reliability_history source_reliability_history_pkey; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.source_reliability_history
    ADD CONSTRAINT source_reliability_history_pkey PRIMARY KEY (history_id);


--
-- Name: sources sources_pkey; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.sources
    ADD CONSTRAINT sources_pkey PRIMARY KEY (source_id);


--
-- Name: claim_evidence_links uq_claim_evidence_relationship; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.claim_evidence_links
    ADD CONSTRAINT uq_claim_evidence_relationship UNIQUE (claim_id, evidence_id, relationship_type);


--
-- Name: sources uq_source_dataset; Type: CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.sources
    ADD CONSTRAINT uq_source_dataset UNIQUE (provider_name, dataset_name);


--
-- Name: review_history review_history_pkey; Type: CONSTRAINT; Schema: manual; Owner: -
--

ALTER TABLE ONLY manual.review_history
    ADD CONSTRAINT review_history_pkey PRIMARY KEY (review_id);


--
-- Name: submissions submissions_pkey; Type: CONSTRAINT; Schema: manual; Owner: -
--

ALTER TABLE ONLY manual.submissions
    ADD CONSTRAINT submissions_pkey PRIMARY KEY (submission_id);


--
-- Name: asset_instrument_relationships asset_instrument_relationships_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.asset_instrument_relationships
    ADD CONSTRAINT asset_instrument_relationships_pkey PRIMARY KEY (relationship_id);


--
-- Name: assets assets_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.assets
    ADD CONSTRAINT assets_pkey PRIMARY KEY (asset_id);


--
-- Name: assets assets_symbol_key; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.assets
    ADD CONSTRAINT assets_symbol_key UNIQUE (symbol);


--
-- Name: candles uq_candle_identity; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles
    ADD CONSTRAINT uq_candle_identity UNIQUE (instrument_id, source_id, timeframe, open_time, price_type, revision_number);


--
-- Name: candles_202612 candles_202612_instrument_id_source_id_timeframe_open_time__key; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles_202612
    ADD CONSTRAINT candles_202612_instrument_id_source_id_timeframe_open_time__key UNIQUE (instrument_id, source_id, timeframe, open_time, price_type, revision_number);


--
-- Name: candles candles_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles
    ADD CONSTRAINT candles_pkey PRIMARY KEY (candle_id, open_time);


--
-- Name: candles_202612 candles_202612_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles_202612
    ADD CONSTRAINT candles_202612_pkey PRIMARY KEY (candle_id, open_time);


--
-- Name: candles_default candles_default_instrument_id_source_id_timeframe_open_time_key; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles_default
    ADD CONSTRAINT candles_default_instrument_id_source_id_timeframe_open_time_key UNIQUE (instrument_id, source_id, timeframe, open_time, price_type, revision_number);


--
-- Name: candles_default candles_default_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.candles_default
    ADD CONSTRAINT candles_default_pkey PRIMARY KEY (candle_id, open_time);


--
-- Name: instruments instruments_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.instruments
    ADD CONSTRAINT instruments_pkey PRIMARY KEY (instrument_id);


--
-- Name: order_book_levels order_book_levels_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.order_book_levels
    ADD CONSTRAINT order_book_levels_pkey PRIMARY KEY (level_id);


--
-- Name: order_book_snapshots order_book_snapshots_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.order_book_snapshots
    ADD CONSTRAINT order_book_snapshots_pkey PRIMARY KEY (snapshot_id);


--
-- Name: quotes quotes_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.quotes
    ADD CONSTRAINT quotes_pkey PRIMARY KEY (quote_id, event_time);


--
-- Name: quotes_202612 quotes_202612_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.quotes_202612
    ADD CONSTRAINT quotes_202612_pkey PRIMARY KEY (quote_id, event_time);


--
-- Name: quotes_default quotes_default_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.quotes_default
    ADD CONSTRAINT quotes_default_pkey PRIMARY KEY (quote_id, event_time);


--
-- Name: ticks ticks_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.ticks
    ADD CONSTRAINT ticks_pkey PRIMARY KEY (tick_id, event_time);


--
-- Name: ticks_202612 ticks_202612_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.ticks_202612
    ADD CONSTRAINT ticks_202612_pkey PRIMARY KEY (tick_id, event_time);


--
-- Name: ticks_default ticks_default_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.ticks_default
    ADD CONSTRAINT ticks_default_pkey PRIMARY KEY (tick_id, event_time);


--
-- Name: trade_provider_identity trade_provider_identity_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trade_provider_identity
    ADD CONSTRAINT trade_provider_identity_pkey PRIMARY KEY (source_id, provider_trade_id);


--
-- Name: trades trades_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trades
    ADD CONSTRAINT trades_pkey PRIMARY KEY (trade_id, event_time);


--
-- Name: trades_202612 trades_202612_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trades_202612
    ADD CONSTRAINT trades_202612_pkey PRIMARY KEY (trade_id, event_time);


--
-- Name: trades_default trades_default_pkey; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trades_default
    ADD CONSTRAINT trades_default_pkey PRIMARY KEY (trade_id, event_time);


--
-- Name: asset_instrument_relationships uq_asset_instrument_relationship; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.asset_instrument_relationships
    ADD CONSTRAINT uq_asset_instrument_relationship UNIQUE (asset_id, instrument_id, relationship_type);


--
-- Name: instruments uq_instrument_identity; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.instruments
    ADD CONSTRAINT uq_instrument_identity UNIQUE NULLS NOT DISTINCT (symbol, instrument_type, exchange_code);


--
-- Name: order_book_levels uq_order_book_snapshot_side_level; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.order_book_levels
    ADD CONSTRAINT uq_order_book_snapshot_side_level UNIQUE (snapshot_id, side, level_number);


--
-- Name: trade_provider_identity uq_trade_provider_identity_record; Type: CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trade_provider_identity
    ADD CONSTRAINT uq_trade_provider_identity_record UNIQUE (trade_id, event_time);


--
-- Name: audit_log audit_log_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (audit_id);


--
-- Name: data_quality_results data_quality_results_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.data_quality_results
    ADD CONSTRAINT data_quality_results_pkey PRIMARY KEY (quality_result_id);


--
-- Name: ingestion_runs ingestion_runs_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.ingestion_runs
    ADD CONSTRAINT ingestion_runs_pkey PRIMARY KEY (ingestion_run_id);


--
-- Name: record_registry record_registry_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.record_registry
    ADD CONSTRAINT record_registry_pkey PRIMARY KEY (record_id);


--
-- Name: source_health source_health_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.source_health
    ADD CONSTRAINT source_health_pkey PRIMARY KEY (health_id);


--
-- Name: system_alerts system_alerts_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.system_alerts
    ADD CONSTRAINT system_alerts_pkey PRIMARY KEY (alert_id);


--
-- Name: validation_failures validation_failures_pkey; Type: CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.validation_failures
    ADD CONSTRAINT validation_failures_pkey PRIMARY KEY (failure_id);


--
-- Name: idx_agent_output_evidence_evidence; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_output_evidence_evidence ON agents.agent_output_evidence_links USING btree (evidence_id);


--
-- Name: idx_agent_output_evidence_output; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_output_evidence_output ON agents.agent_output_evidence_links USING btree (output_id);


--
-- Name: idx_agent_outputs_run; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_outputs_run ON agents.agent_outputs USING btree (run_id);


--
-- Name: idx_agent_outputs_type_time; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_outputs_type_time ON agents.agent_outputs USING btree (output_type, created_at DESC);


--
-- Name: idx_agent_performance_name_period; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_performance_name_period ON agents.performance_evaluations USING btree (agent_name, evaluation_period_start DESC);


--
-- Name: idx_agent_runs_name_time; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_runs_name_time ON agents.agent_runs USING btree (agent_name, created_at DESC);


--
-- Name: idx_agent_runs_status; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_agent_runs_status ON agents.agent_runs USING btree (run_status, created_at DESC);


--
-- Name: idx_forecast_outcomes_observed; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_forecast_outcomes_observed ON agents.forecast_outcomes USING btree (observed_at DESC);


--
-- Name: idx_forecasts_instrument_target_time; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_forecasts_instrument_target_time ON agents.forecast_records USING btree (instrument_id, target_time DESC);


--
-- Name: idx_forecasts_run; Type: INDEX; Schema: agents; Owner: -
--

CREATE INDEX idx_forecasts_run ON agents.forecast_records USING btree (run_id);


--
-- Name: idx_claim_evidence_claim; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_claim_evidence_claim ON evidence.claim_evidence_links USING btree (claim_id);


--
-- Name: idx_claim_evidence_evidence; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_claim_evidence_evidence ON evidence.claim_evidence_links USING btree (evidence_id);


--
-- Name: idx_claims_metadata; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_claims_metadata ON evidence.claims USING gin (metadata);


--
-- Name: idx_claims_status; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_claims_status ON evidence.claims USING btree (claim_status);


--
-- Name: idx_claims_type; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_claims_type ON evidence.claims USING btree (claim_type);


--
-- Name: idx_evidence_items_metadata; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_evidence_items_metadata ON evidence.evidence_items USING gin (metadata);


--
-- Name: idx_evidence_items_published; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_evidence_items_published ON evidence.evidence_items USING btree (published_at DESC);


--
-- Name: idx_evidence_items_source; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_evidence_items_source ON evidence.evidence_items USING btree (source_id);


--
-- Name: idx_evidence_items_type; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_evidence_items_type ON evidence.evidence_items USING btree (evidence_type);


--
-- Name: idx_source_reliability_history; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_source_reliability_history ON evidence.source_reliability_history USING btree (source_id, valid_from DESC);


--
-- Name: idx_sources_active; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_sources_active ON evidence.sources USING btree (is_active);


--
-- Name: idx_sources_provider; Type: INDEX; Schema: evidence; Owner: -
--

CREATE INDEX idx_sources_provider ON evidence.sources USING btree (provider_name);


--
-- Name: idx_manual_review_history_submission; Type: INDEX; Schema: manual; Owner: -
--

CREATE INDEX idx_manual_review_history_submission ON manual.review_history USING btree (submission_id, reviewed_at DESC);


--
-- Name: idx_manual_submissions_status; Type: INDEX; Schema: manual; Owner: -
--

CREATE INDEX idx_manual_submissions_status ON manual.submissions USING btree (review_status, submitted_at DESC);


--
-- Name: idx_manual_submissions_submitter; Type: INDEX; Schema: manual; Owner: -
--

CREATE INDEX idx_manual_submissions_submitter ON manual.submissions USING btree (submitted_by, submitted_at DESC);


--
-- Name: idx_candles_instrument_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_candles_instrument_time ON ONLY market.candles USING btree (instrument_id, open_time DESC);


--
-- Name: candles_202612_instrument_id_open_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX candles_202612_instrument_id_open_time_idx ON market.candles_202612 USING btree (instrument_id, open_time DESC);


--
-- Name: idx_candles_source_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_candles_source_time ON ONLY market.candles USING btree (source_id, open_time DESC);


--
-- Name: candles_202612_source_id_open_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX candles_202612_source_id_open_time_idx ON market.candles_202612 USING btree (source_id, open_time DESC);


--
-- Name: candles_default_instrument_id_open_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX candles_default_instrument_id_open_time_idx ON market.candles_default USING btree (instrument_id, open_time DESC);


--
-- Name: candles_default_source_id_open_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX candles_default_source_id_open_time_idx ON market.candles_default USING btree (source_id, open_time DESC);


--
-- Name: idx_asset_instrument_asset; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_asset_instrument_asset ON market.asset_instrument_relationships USING btree (asset_id);


--
-- Name: idx_asset_instrument_instrument; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_asset_instrument_instrument ON market.asset_instrument_relationships USING btree (instrument_id);


--
-- Name: idx_instruments_symbol; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_instruments_symbol ON market.instruments USING btree (symbol);


--
-- Name: idx_order_book_levels_snapshot; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_order_book_levels_snapshot ON market.order_book_levels USING btree (snapshot_id);


--
-- Name: idx_order_book_snapshots_instrument_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_order_book_snapshots_instrument_time ON market.order_book_snapshots USING btree (instrument_id, event_time DESC);


--
-- Name: idx_order_book_snapshots_source_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_order_book_snapshots_source_time ON market.order_book_snapshots USING btree (source_id, event_time DESC);


--
-- Name: idx_quotes_instrument_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_quotes_instrument_time ON ONLY market.quotes USING btree (instrument_id, event_time DESC);


--
-- Name: idx_quotes_source_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_quotes_source_time ON ONLY market.quotes USING btree (source_id, event_time DESC);


--
-- Name: idx_ticks_instrument_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_ticks_instrument_time ON ONLY market.ticks USING btree (instrument_id, event_time DESC);


--
-- Name: idx_ticks_source_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_ticks_source_time ON ONLY market.ticks USING btree (source_id, event_time DESC);


--
-- Name: idx_trades_instrument_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_trades_instrument_time ON ONLY market.trades USING btree (instrument_id, event_time DESC);


--
-- Name: idx_trades_source_time; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX idx_trades_source_time ON ONLY market.trades USING btree (source_id, event_time DESC);


--
-- Name: quotes_202612_instrument_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX quotes_202612_instrument_id_event_time_idx ON market.quotes_202612 USING btree (instrument_id, event_time DESC);


--
-- Name: quotes_202612_source_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX quotes_202612_source_id_event_time_idx ON market.quotes_202612 USING btree (source_id, event_time DESC);


--
-- Name: quotes_default_instrument_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX quotes_default_instrument_id_event_time_idx ON market.quotes_default USING btree (instrument_id, event_time DESC);


--
-- Name: quotes_default_source_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX quotes_default_source_id_event_time_idx ON market.quotes_default USING btree (source_id, event_time DESC);


--
-- Name: ticks_202612_instrument_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX ticks_202612_instrument_id_event_time_idx ON market.ticks_202612 USING btree (instrument_id, event_time DESC);


--
-- Name: ticks_202612_source_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX ticks_202612_source_id_event_time_idx ON market.ticks_202612 USING btree (source_id, event_time DESC);


--
-- Name: ticks_default_instrument_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX ticks_default_instrument_id_event_time_idx ON market.ticks_default USING btree (instrument_id, event_time DESC);


--
-- Name: ticks_default_source_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX ticks_default_source_id_event_time_idx ON market.ticks_default USING btree (source_id, event_time DESC);


--
-- Name: trades_202612_instrument_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX trades_202612_instrument_id_event_time_idx ON market.trades_202612 USING btree (instrument_id, event_time DESC);


--
-- Name: trades_202612_source_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX trades_202612_source_id_event_time_idx ON market.trades_202612 USING btree (source_id, event_time DESC);


--
-- Name: trades_default_instrument_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX trades_default_instrument_id_event_time_idx ON market.trades_default USING btree (instrument_id, event_time DESC);


--
-- Name: trades_default_source_id_event_time_idx; Type: INDEX; Schema: market; Owner: -
--

CREATE INDEX trades_default_source_id_event_time_idx ON market.trades_default USING btree (source_id, event_time DESC);


--
-- Name: idx_audit_log_actor; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_audit_log_actor ON system.audit_log USING btree (actor_type, actor_id, event_time DESC);


--
-- Name: idx_audit_log_entity; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_audit_log_entity ON system.audit_log USING btree (entity_type, entity_id, event_time DESC);


--
-- Name: idx_audit_log_event_time; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_audit_log_event_time ON system.audit_log USING btree (event_time DESC);


--
-- Name: idx_ingestion_runs_source_time; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_ingestion_runs_source_time ON system.ingestion_runs USING btree (source_id, created_at DESC);


--
-- Name: idx_ingestion_runs_status; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_ingestion_runs_status ON system.ingestion_runs USING btree (run_status, created_at DESC);


--
-- Name: idx_quality_results_entity_time; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_quality_results_entity_time ON system.data_quality_results USING btree (entity_type, evaluation_time DESC);


--
-- Name: idx_quality_results_source_time; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_quality_results_source_time ON system.data_quality_results USING btree (source_id, evaluation_time DESC);


--
-- Name: idx_record_registry_entity; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_record_registry_entity ON system.record_registry USING btree (entity_type);


--
-- Name: idx_source_health_source_time; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_source_health_source_time ON system.source_health USING btree (source_id, checked_at DESC);


--
-- Name: idx_source_health_status_time; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_source_health_status_time ON system.source_health USING btree (health_status, checked_at DESC);


--
-- Name: idx_system_alerts_entity; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_system_alerts_entity ON system.system_alerts USING btree (entity_type, entity_id, triggered_at DESC);


--
-- Name: idx_system_alerts_status_severity; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_system_alerts_status_severity ON system.system_alerts USING btree (alert_status, severity, triggered_at DESC);


--
-- Name: idx_validation_failures_entity; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_validation_failures_entity ON system.validation_failures USING btree (entity_type, record_id);


--
-- Name: idx_validation_failures_run; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_validation_failures_run ON system.validation_failures USING btree (ingestion_run_id);


--
-- Name: idx_validation_failures_status; Type: INDEX; Schema: system; Owner: -
--

CREATE INDEX idx_validation_failures_status ON system.validation_failures USING btree (resolution_status, detected_at DESC);


--
-- Name: uq_record_registry_id_partition; Type: INDEX; Schema: system; Owner: -
--

CREATE UNIQUE INDEX uq_record_registry_id_partition ON system.record_registry USING btree (record_id, partition_key);


--
-- Name: candles_202612_instrument_id_open_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_candles_instrument_time ATTACH PARTITION market.candles_202612_instrument_id_open_time_idx;


--
-- Name: candles_202612_instrument_id_source_id_timeframe_open_time__key; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.uq_candle_identity ATTACH PARTITION market.candles_202612_instrument_id_source_id_timeframe_open_time__key;


--
-- Name: candles_202612_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.candles_pkey ATTACH PARTITION market.candles_202612_pkey;


--
-- Name: candles_202612_source_id_open_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_candles_source_time ATTACH PARTITION market.candles_202612_source_id_open_time_idx;


--
-- Name: candles_default_instrument_id_open_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_candles_instrument_time ATTACH PARTITION market.candles_default_instrument_id_open_time_idx;


--
-- Name: candles_default_instrument_id_source_id_timeframe_open_time_key; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.uq_candle_identity ATTACH PARTITION market.candles_default_instrument_id_source_id_timeframe_open_time_key;


--
-- Name: candles_default_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.candles_pkey ATTACH PARTITION market.candles_default_pkey;


--
-- Name: candles_default_source_id_open_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_candles_source_time ATTACH PARTITION market.candles_default_source_id_open_time_idx;


--
-- Name: quotes_202612_instrument_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_quotes_instrument_time ATTACH PARTITION market.quotes_202612_instrument_id_event_time_idx;


--
-- Name: quotes_202612_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.quotes_pkey ATTACH PARTITION market.quotes_202612_pkey;


--
-- Name: quotes_202612_source_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_quotes_source_time ATTACH PARTITION market.quotes_202612_source_id_event_time_idx;


--
-- Name: quotes_default_instrument_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_quotes_instrument_time ATTACH PARTITION market.quotes_default_instrument_id_event_time_idx;


--
-- Name: quotes_default_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.quotes_pkey ATTACH PARTITION market.quotes_default_pkey;


--
-- Name: quotes_default_source_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_quotes_source_time ATTACH PARTITION market.quotes_default_source_id_event_time_idx;


--
-- Name: ticks_202612_instrument_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_ticks_instrument_time ATTACH PARTITION market.ticks_202612_instrument_id_event_time_idx;


--
-- Name: ticks_202612_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.ticks_pkey ATTACH PARTITION market.ticks_202612_pkey;


--
-- Name: ticks_202612_source_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_ticks_source_time ATTACH PARTITION market.ticks_202612_source_id_event_time_idx;


--
-- Name: ticks_default_instrument_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_ticks_instrument_time ATTACH PARTITION market.ticks_default_instrument_id_event_time_idx;


--
-- Name: ticks_default_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.ticks_pkey ATTACH PARTITION market.ticks_default_pkey;


--
-- Name: ticks_default_source_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_ticks_source_time ATTACH PARTITION market.ticks_default_source_id_event_time_idx;


--
-- Name: trades_202612_instrument_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_trades_instrument_time ATTACH PARTITION market.trades_202612_instrument_id_event_time_idx;


--
-- Name: trades_202612_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.trades_pkey ATTACH PARTITION market.trades_202612_pkey;


--
-- Name: trades_202612_source_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_trades_source_time ATTACH PARTITION market.trades_202612_source_id_event_time_idx;


--
-- Name: trades_default_instrument_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_trades_instrument_time ATTACH PARTITION market.trades_default_instrument_id_event_time_idx;


--
-- Name: trades_default_pkey; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.trades_pkey ATTACH PARTITION market.trades_default_pkey;


--
-- Name: trades_default_source_id_event_time_idx; Type: INDEX ATTACH; Schema: market; Owner: -
--

ALTER INDEX market.idx_trades_source_time ATTACH PARTITION market.trades_default_source_id_event_time_idx;


--
-- Name: candles trg_register_candle_id; Type: TRIGGER; Schema: market; Owner: -
--

CREATE TRIGGER trg_register_candle_id BEFORE INSERT ON market.candles FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();


--
-- Name: trades trg_register_provider_trade_identity; Type: TRIGGER; Schema: market; Owner: -
--

CREATE TRIGGER trg_register_provider_trade_identity AFTER INSERT ON market.trades FOR EACH ROW EXECUTE FUNCTION market.register_provider_trade_identity();


--
-- Name: quotes trg_register_quote_id; Type: TRIGGER; Schema: market; Owner: -
--

CREATE TRIGGER trg_register_quote_id BEFORE INSERT ON market.quotes FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();


--
-- Name: ticks trg_register_tick_id; Type: TRIGGER; Schema: market; Owner: -
--

CREATE TRIGGER trg_register_tick_id BEFORE INSERT ON market.ticks FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();


--
-- Name: trades trg_register_trade_id; Type: TRIGGER; Schema: market; Owner: -
--

CREATE TRIGGER trg_register_trade_id BEFORE INSERT ON market.trades FOR EACH ROW EXECUTE FUNCTION system.register_partitioned_market_record();


--
-- Name: agent_outputs agent_outputs_run_id_fkey; Type: FK CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_outputs
    ADD CONSTRAINT agent_outputs_run_id_fkey FOREIGN KEY (run_id) REFERENCES agents.agent_runs(run_id);


--
-- Name: agent_output_evidence_links fk_agent_output_evidence_evidence; Type: FK CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_output_evidence_links
    ADD CONSTRAINT fk_agent_output_evidence_evidence FOREIGN KEY (evidence_id) REFERENCES evidence.evidence_items(evidence_id) ON DELETE RESTRICT;


--
-- Name: agent_output_evidence_links fk_agent_output_evidence_output; Type: FK CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.agent_output_evidence_links
    ADD CONSTRAINT fk_agent_output_evidence_output FOREIGN KEY (output_id) REFERENCES agents.agent_outputs(output_id) ON DELETE RESTRICT;


--
-- Name: forecast_outcomes forecast_outcomes_forecast_id_fkey; Type: FK CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.forecast_outcomes
    ADD CONSTRAINT forecast_outcomes_forecast_id_fkey FOREIGN KEY (forecast_id) REFERENCES agents.forecast_records(forecast_id);


--
-- Name: forecast_records forecast_records_instrument_id_fkey; Type: FK CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.forecast_records
    ADD CONSTRAINT forecast_records_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: forecast_records forecast_records_run_id_fkey; Type: FK CONSTRAINT; Schema: agents; Owner: -
--

ALTER TABLE ONLY agents.forecast_records
    ADD CONSTRAINT forecast_records_run_id_fkey FOREIGN KEY (run_id) REFERENCES agents.agent_runs(run_id);


--
-- Name: claim_evidence_links claim_evidence_links_claim_id_fkey; Type: FK CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.claim_evidence_links
    ADD CONSTRAINT claim_evidence_links_claim_id_fkey FOREIGN KEY (claim_id) REFERENCES evidence.claims(claim_id);


--
-- Name: claim_evidence_links claim_evidence_links_evidence_id_fkey; Type: FK CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.claim_evidence_links
    ADD CONSTRAINT claim_evidence_links_evidence_id_fkey FOREIGN KEY (evidence_id) REFERENCES evidence.evidence_items(evidence_id);


--
-- Name: evidence_items evidence_items_source_id_fkey; Type: FK CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.evidence_items
    ADD CONSTRAINT evidence_items_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: source_reliability_history source_reliability_history_source_id_fkey; Type: FK CONSTRAINT; Schema: evidence; Owner: -
--

ALTER TABLE ONLY evidence.source_reliability_history
    ADD CONSTRAINT source_reliability_history_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: review_history review_history_submission_id_fkey; Type: FK CONSTRAINT; Schema: manual; Owner: -
--

ALTER TABLE ONLY manual.review_history
    ADD CONSTRAINT review_history_submission_id_fkey FOREIGN KEY (submission_id) REFERENCES manual.submissions(submission_id);


--
-- Name: asset_instrument_relationships asset_instrument_relationships_asset_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.asset_instrument_relationships
    ADD CONSTRAINT asset_instrument_relationships_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES market.assets(asset_id);


--
-- Name: asset_instrument_relationships asset_instrument_relationships_instrument_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.asset_instrument_relationships
    ADD CONSTRAINT asset_instrument_relationships_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: candles candles_instrument_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.candles
    ADD CONSTRAINT candles_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: candles candles_source_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.candles
    ADD CONSTRAINT candles_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: candles fk_candles_record_registry; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.candles
    ADD CONSTRAINT fk_candles_record_registry FOREIGN KEY (candle_id, open_time) REFERENCES system.record_registry(record_id, partition_key) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: quotes fk_quotes_record_registry; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.quotes
    ADD CONSTRAINT fk_quotes_record_registry FOREIGN KEY (quote_id, event_time) REFERENCES system.record_registry(record_id, partition_key) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: ticks fk_ticks_record_registry; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.ticks
    ADD CONSTRAINT fk_ticks_record_registry FOREIGN KEY (tick_id, event_time) REFERENCES system.record_registry(record_id, partition_key) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: trade_provider_identity fk_trade_provider_identity_trade; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trade_provider_identity
    ADD CONSTRAINT fk_trade_provider_identity_trade FOREIGN KEY (trade_id, event_time) REFERENCES market.trades(trade_id, event_time) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: trades fk_trades_record_registry; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.trades
    ADD CONSTRAINT fk_trades_record_registry FOREIGN KEY (trade_id, event_time) REFERENCES system.record_registry(record_id, partition_key) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: order_book_levels order_book_levels_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.order_book_levels
    ADD CONSTRAINT order_book_levels_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES market.order_book_snapshots(snapshot_id);


--
-- Name: order_book_snapshots order_book_snapshots_instrument_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.order_book_snapshots
    ADD CONSTRAINT order_book_snapshots_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: order_book_snapshots order_book_snapshots_source_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.order_book_snapshots
    ADD CONSTRAINT order_book_snapshots_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: quotes quotes_instrument_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.quotes
    ADD CONSTRAINT quotes_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: quotes quotes_source_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.quotes
    ADD CONSTRAINT quotes_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: ticks ticks_instrument_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.ticks
    ADD CONSTRAINT ticks_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: ticks ticks_source_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.ticks
    ADD CONSTRAINT ticks_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: trade_provider_identity trade_provider_identity_source_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE ONLY market.trade_provider_identity
    ADD CONSTRAINT trade_provider_identity_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: trades trades_instrument_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.trades
    ADD CONSTRAINT trades_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES market.instruments(instrument_id);


--
-- Name: trades trades_source_id_fkey; Type: FK CONSTRAINT; Schema: market; Owner: -
--

ALTER TABLE market.trades
    ADD CONSTRAINT trades_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: data_quality_results data_quality_results_ingestion_run_id_fkey; Type: FK CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.data_quality_results
    ADD CONSTRAINT data_quality_results_ingestion_run_id_fkey FOREIGN KEY (ingestion_run_id) REFERENCES system.ingestion_runs(ingestion_run_id);


--
-- Name: data_quality_results data_quality_results_source_id_fkey; Type: FK CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.data_quality_results
    ADD CONSTRAINT data_quality_results_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: validation_failures fk_validation_failure_record_registry; Type: FK CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.validation_failures
    ADD CONSTRAINT fk_validation_failure_record_registry FOREIGN KEY (record_id, partition_key) REFERENCES system.record_registry(record_id, partition_key) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: ingestion_runs ingestion_runs_source_id_fkey; Type: FK CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.ingestion_runs
    ADD CONSTRAINT ingestion_runs_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: source_health source_health_source_id_fkey; Type: FK CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.source_health
    ADD CONSTRAINT source_health_source_id_fkey FOREIGN KEY (source_id) REFERENCES evidence.sources(source_id);


--
-- Name: validation_failures validation_failures_ingestion_run_id_fkey; Type: FK CONSTRAINT; Schema: system; Owner: -
--

ALTER TABLE ONLY system.validation_failures
    ADD CONSTRAINT validation_failures_ingestion_run_id_fkey FOREIGN KEY (ingestion_run_id) REFERENCES system.ingestion_runs(ingestion_run_id);


--
-- PostgreSQL database dump complete
--

\unrestrict 4OUNlatZ4cfuC5yQlOz5TOnxvMOYN7SiLmb6S2aXgTDzYXunYurcayidwwAQ9E8

