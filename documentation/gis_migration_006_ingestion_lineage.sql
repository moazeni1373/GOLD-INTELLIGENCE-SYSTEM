BEGIN;

ALTER TABLE market.price_observations
ADD COLUMN IF NOT EXISTS ingestion_run_id UUID;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'market.price_observations'::regclass
          AND conname = 'fk_price_observations_ingestion_run'
    ) THEN
        ALTER TABLE market.price_observations
        ADD CONSTRAINT fk_price_observations_ingestion_run
        FOREIGN KEY (ingestion_run_id)
        REFERENCES system.ingestion_runs(ingestion_run_id)
        ON DELETE RESTRICT;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS
idx_price_observations_ingestion_run
ON market.price_observations(ingestion_run_id)
WHERE ingestion_run_id IS NOT NULL;

COMMIT;
