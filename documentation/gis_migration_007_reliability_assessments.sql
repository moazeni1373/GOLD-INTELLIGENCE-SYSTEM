BEGIN;

CREATE TABLE evidence.source_reliability_assessments (
    assessment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    source_id UUID NOT NULL
        REFERENCES evidence.sources(source_id),

    proposed_score NUMERIC(5,2) NOT NULL,
    approved_score NUMERIC(5,2),

    proposed_valid_from TIMESTAMPTZ NOT NULL,

    assessment_method VARCHAR(100) NOT NULL,
    assessment_reason TEXT,
    assessed_by VARCHAR(100) NOT NULL,

    status VARCHAR(30) NOT NULL DEFAULT 'PENDING_REVIEW',

    reviewed_by VARCHAR(100),
    reviewed_at TIMESTAMPTZ,
    review_notes TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT chk_assessment_proposed_score
        CHECK (proposed_score BETWEEN 0 AND 100),

    CONSTRAINT chk_assessment_approved_score
        CHECK (
            approved_score IS NULL
            OR approved_score BETWEEN 0 AND 100
        ),

    CONSTRAINT chk_assessment_status
        CHECK (
            status IN (
                'PENDING_REVIEW',
                'APPROVED',
                'APPROVED_WITH_EDITS',
                'REJECTED',
                'NEEDS_MORE_INFORMATION'
            )
        ),

    CONSTRAINT chk_assessment_review_fields
        CHECK (
            (
                status IN ('PENDING_REVIEW', 'NEEDS_MORE_INFORMATION')
                AND approved_score IS NULL
            )
            OR
            (
                status IN ('APPROVED', 'APPROVED_WITH_EDITS')
                AND approved_score IS NOT NULL
                AND reviewed_by IS NOT NULL
                AND reviewed_at IS NOT NULL
            )
            OR
            (
                status = 'REJECTED'
                AND approved_score IS NULL
                AND reviewed_by IS NOT NULL
                AND reviewed_at IS NOT NULL
            )
        )
);

CREATE INDEX idx_reliability_assessments_source
    ON evidence.source_reliability_assessments
    (source_id, created_at DESC);

CREATE INDEX idx_reliability_assessments_status
    ON evidence.source_reliability_assessments
    (status, created_at);

CREATE OR REPLACE FUNCTION
evidence.approve_source_reliability_assessment(
    p_assessment_id UUID,
    p_reviewer VARCHAR(100),
    p_approved_score NUMERIC DEFAULT NULL,
    p_review_notes TEXT DEFAULT NULL
)
RETURNS UUID
LANGUAGE plpgsql
AS $function$
DECLARE
    v_assessment evidence.source_reliability_assessments%ROWTYPE;
    v_history_id UUID;
    v_effective_from TIMESTAMPTZ;
    v_latest_valid_from TIMESTAMPTZ;
    v_final_score NUMERIC(5,2);
    v_final_status VARCHAR(30);
BEGIN
    SELECT *
    INTO v_assessment
    FROM evidence.source_reliability_assessments
    WHERE assessment_id = p_assessment_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Assessment not found: %', p_assessment_id;
    END IF;

    IF v_assessment.status <> 'PENDING_REVIEW' THEN
        RAISE EXCEPTION
            'Assessment is not pending review. Current status: %',
            v_assessment.status;
    END IF;

    IF p_reviewer IS NULL OR btrim(p_reviewer) = '' THEN
        RAISE EXCEPTION 'Reviewer is required';
    END IF;

    v_final_score := COALESCE(
        p_approved_score,
        v_assessment.proposed_score
    );

    IF v_final_score < 0 OR v_final_score > 100 THEN
        RAISE EXCEPTION 'Approved score must be between 0 and 100';
    END IF;

    v_effective_from := v_assessment.proposed_valid_from;

    PERFORM 1
    FROM evidence.sources
    WHERE source_id = v_assessment.source_id
    FOR UPDATE;

    SELECT MAX(valid_from)
    INTO v_latest_valid_from
    FROM evidence.source_reliability_history
    WHERE source_id = v_assessment.source_id;

    IF v_latest_valid_from IS NOT NULL
       AND v_effective_from <= v_latest_valid_from THEN
        RAISE EXCEPTION
            'Effective time must be later than the latest historical valid_from: %',
            v_latest_valid_from;
    END IF;

    UPDATE evidence.source_reliability_history
    SET valid_until = v_effective_from
    WHERE source_id = v_assessment.source_id
      AND valid_until IS NULL;

    v_final_status := CASE
        WHEN v_final_score = v_assessment.proposed_score
            THEN 'APPROVED'
        ELSE 'APPROVED_WITH_EDITS'
    END;

    UPDATE evidence.source_reliability_assessments
    SET
        approved_score = v_final_score,
        status = v_final_status,
        reviewed_by = p_reviewer,
        reviewed_at = now(),
        review_notes = p_review_notes,
        updated_at = now()
    WHERE assessment_id = p_assessment_id;

    INSERT INTO evidence.source_reliability_history (
        source_id,
        reliability_score,
        valid_from,
        valid_until,
        assessment_method,
        assessment_reason,
        assessed_by
    )
    VALUES (
        v_assessment.source_id,
        v_final_score,
        v_effective_from,
        NULL,
        v_assessment.assessment_method,
        v_assessment.assessment_reason,
        p_reviewer
    )
    RETURNING history_id INTO v_history_id;

    RETURN v_history_id;
END;
$function$;

COMMIT;