CREATE TABLE IF NOT EXISTS s04.normalization_job (
    job_id text PRIMARY KEY,
    idem text NOT NULL UNIQUE,
    operation_id text NOT NULL UNIQUE,
    event_id text NOT NULL UNIQUE,
    submission jsonb NOT NULL,
    priority integer NOT NULL,
    available_at timestamptz NOT NULL,
    state text NOT NULL CHECK (state IN ('accepted','activating','running','finishing','succeeded','rejected')),
    revision bigint NOT NULL DEFAULT 1,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    worker text,
    binding_id text UNIQUE,
    grant_record jsonb,
    finish jsonb,
    barrier jsonb
);
CREATE INDEX IF NOT EXISTS normalize_ready ON s04.normalization_job(priority DESC,available_at,job_id)
WHERE state='accepted';
CREATE TABLE IF NOT EXISTS s04.claim_request (
    worker text NOT NULL,
    request_id text NOT NULL,
    request_hash text NOT NULL,
    job_id text REFERENCES s04.normalization_job(job_id),
    lease_seconds integer NOT NULL,
    admission_receipt jsonb,
    PRIMARY KEY(worker,request_id),
    UNIQUE(job_id)
);
ALTER TABLE s04.claim_request ADD COLUMN IF NOT EXISTS admission_receipt jsonb;
CREATE TABLE IF NOT EXISTS s04.job_event (
    job_id text NOT NULL REFERENCES s04.normalization_job(job_id),
    revision bigint NOT NULL,
    state text NOT NULL,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(job_id,revision)
);
