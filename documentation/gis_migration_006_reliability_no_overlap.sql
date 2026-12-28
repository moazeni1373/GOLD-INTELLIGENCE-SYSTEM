BEGIN;

CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE evidence.source_reliability_history
ADD CONSTRAINT ex_source_reliability_no_overlap
EXCLUDE USING gist (
    source_id WITH =,
    tstzrange(
        valid_from,
        COALESCE(valid_until, 'infinity'::timestamptz),
        '[)'
    ) WITH &&
);

COMMIT;