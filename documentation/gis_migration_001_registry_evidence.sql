-- GOLD INTELLIGENCE SYSTEM
-- Migration: 001_complete_record_registry_and_evidence_links
-- Target: PostgreSQL 17
-- Purpose: Complete D-064 registry metadata, enforce the candles composite FK,
-- and add normalized agent-output/evidence links (D-063).
-- Transactional and non-destructive: no existing columns or data are dropped.
-- D-065 partitioning is deliberately separate; it requires coordinated PK/FK
-- changes, especially for order_book_levels -> order_book_snapshots.

BEGIN;
SET LOCAL lock_timeout = '10s';
SET LOCAL statement_timeout = '5min';

DO $precheck$
BEGIN
    IF to_regclass('system.record_registry') IS NULL
       OR to_regclass('market.candles') IS NULL
       OR to_regclass('agents.agent_outputs') IS NULL
       OR to_regclass('evidence.evidence_items') IS NULL THEN
        RAISE EXCEPTION 'GIS migration precondition failed: required table missing';
    END IF;
END
$precheck$;

-- D-064: extend central registry.
ALTER TABLE system.record_registry
    ADD COLUMN IF NOT EXISTS partition_key timestamptz,
    ADD COLUMN IF NOT EXISTS schema_version integer;

-- Backfill candle registry rows where the partition key is determinable.
UPDATE system.record_registry rr
SET partition_key = c.open_time,
    schema_version = COALESCE(rr.schema_version, 1)
FROM market.candles c
WHERE rr.record_id = c.candle_id
  AND rr.entity_type = 'market.candles'
  AND rr.partition_key IS NULL;

-- Never guess keys for orphaned/unknown registry rows.
DO $registry_validation$
DECLARE unresolved_count bigint;
BEGIN
    SELECT COUNT(*) INTO unresolved_count
    FROM system.record_registry
    WHERE partition_key IS NULL OR schema_version IS NULL;

    IF unresolved_count > 0 THEN
        RAISE EXCEPTION
          'Registry migration stopped: % row(s) have unknown partition_key/schema_version. Resolve explicitly and retry.',
          unresolved_count;
    END IF;
END
$registry_validation$;

ALTER TABLE system.record_registry
    ALTER COLUMN partition_key SET NOT NULL,
    ALTER COLUMN schema_version SET DEFAULT 1,
    ALTER COLUMN schema_version SET NOT NULL;

ALTER TABLE system.record_registry
    ADD CONSTRAINT chk_record_registry_schema_version CHECK (schema_version > 0);

-- Preserve globally unique record_id PK; add composite candidate key for FKs
-- from partitioned tables.
CREATE UNIQUE INDEX IF NOT EXISTS uq_record_registry_id_partition
    ON system.record_registry (record_id, partition_key);

CREATE OR REPLACE FUNCTION system.register_candle_id()
RETURNS trigger
LANGUAGE plpgsql
AS $function$
BEGIN
    INSERT INTO system.record_registry
        (record_id, entity_type, partition_key, schema_version)
    VALUES
        (NEW.candle_id, 'market.candles', NEW.open_time, 1);
    RETURN NEW;
END;
$function$;

ALTER TABLE market.candles
    DROP CONSTRAINT IF EXISTS fk_candles_record_registry;

ALTER TABLE market.candles
    ADD CONSTRAINT fk_candles_record_registry
    FOREIGN KEY (candle_id, open_time)
    REFERENCES system.record_registry (record_id, partition_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT
    NOT VALID;

ALTER TABLE market.candles
    VALIDATE CONSTRAINT fk_candles_record_registry;

-- D-063: normalized M:N link. Keep legacy JSONB evidence_references during
-- application transition; its contents are not assumed to be UUIDs.
CREATE TABLE IF NOT EXISTS agents.agent_output_evidence_links (
    link_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    output_id uuid NOT NULL,
    evidence_id uuid NOT NULL,
    relationship_type varchar(20) NOT NULL DEFAULT 'REFERENCES',
    relevance_score numeric(5,2),
    rationale text,
    linked_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_agent_output_evidence_output
        FOREIGN KEY (output_id) REFERENCES agents.agent_outputs(output_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_agent_output_evidence_evidence
        FOREIGN KEY (evidence_id) REFERENCES evidence.evidence_items(evidence_id)
        ON DELETE RESTRICT,
    CONSTRAINT chk_agent_output_evidence_relationship
        CHECK (relationship_type IN ('REFERENCES','SUPPORTS','CONTRADICTS','CONTEXT')),
    CONSTRAINT chk_agent_output_evidence_relevance
        CHECK (relevance_score IS NULL OR (relevance_score >= 0 AND relevance_score <= 100)),
    CONSTRAINT uq_agent_output_evidence_relationship
        UNIQUE (output_id, evidence_id, relationship_type)
);

CREATE INDEX IF NOT EXISTS idx_agent_output_evidence_output
    ON agents.agent_output_evidence_links (output_id);
CREATE INDEX IF NOT EXISTS idx_agent_output_evidence_evidence
    ON agents.agent_output_evidence_links (evidence_id);

-- Generic validation records may refer to non-partitioned entities too;
-- partition_key is therefore nullable. MATCH SIMPLE skips the FK if NULL.
ALTER TABLE system.validation_failures
    ADD COLUMN IF NOT EXISTS partition_key timestamptz;
ALTER TABLE system.validation_failures
    DROP CONSTRAINT IF EXISTS fk_validation_failure_record_registry;
ALTER TABLE system.validation_failures
    ADD CONSTRAINT fk_validation_failure_record_registry
    FOREIGN KEY (record_id, partition_key)
    REFERENCES system.record_registry (record_id, partition_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT
    NOT VALID;
ALTER TABLE system.validation_failures
    VALIDATE CONSTRAINT fk_validation_failure_record_registry;

COMMIT;

-- Verification queries:
-- \d system.record_registry
-- \d market.candles
-- \d agents.agent_output_evidence_links
-- \d system.validation_failures
