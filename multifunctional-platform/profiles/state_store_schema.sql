CREATE TABLE IF NOT EXISTS s03.schema_version (
    version integer PRIMARY KEY,
    installed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS s03.resource_head (
    kind text NOT NULL,
    resource_id text NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    record_hash char(64) NOT NULL,
    record jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (kind, resource_id)
);

CREATE TABLE IF NOT EXISTS s03.resource_revision (
    kind text NOT NULL,
    resource_id text NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    record_hash char(64) NOT NULL,
    record jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    command_id text NOT NULL,
    audit_id text NOT NULL,
    PRIMARY KEY (kind, resource_id, revision),
    UNIQUE (command_id, kind, resource_id)
);

CREATE TABLE IF NOT EXISTS s03.command_receipt (
    command_id text PRIMARY KEY,
    command_hash char(64) NOT NULL,
    principal_role text NOT NULL,
    principal_subject text NOT NULL,
    actor jsonb NOT NULL,
    receipt jsonb NOT NULL,
    committed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS s03.audit_event (
    sequence bigserial PRIMARY KEY,
    audit_id text NOT NULL,
    action_id text NOT NULL,
    command_id text NOT NULL,
    actor jsonb NOT NULL,
    kind text NOT NULL,
    resource_id text NOT NULL,
    action text NOT NULL,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    trace_id text NOT NULL,
    details_hash char(64) NOT NULL,
    evidence jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS audit_event_resource_cursor
    ON s03.audit_event(kind, resource_id, sequence DESC);

CREATE TABLE IF NOT EXISTS s03.outbox_event (
    position bigserial UNIQUE NOT NULL,
    event_id text PRIMARY KEY,
    idempotency_key text NOT NULL UNIQUE,
    kind text NOT NULL,
    resource_id text NOT NULL,
    envelope jsonb NOT NULL,
    available_at timestamptz NOT NULL,
    priority smallint NOT NULL CHECK (priority BETWEEN 0 AND 9),
    committed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    acked_at timestamptz,
    ack_job_id text,
    ack_input_hash char(64)
);

INSERT INTO s03.schema_version(version) VALUES (1) ON CONFLICT DO NOTHING;
INSERT INTO s03.schema_version(version) VALUES (2) ON CONFLICT DO NOTHING;
INSERT INTO s03.schema_version(version) VALUES (3) ON CONFLICT DO NOTHING;
INSERT INTO s03.schema_version(version) VALUES (4) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS s03.resource_fence (
    kind text NOT NULL,
    resource_id text NOT NULL,
    fence bigint NOT NULL CHECK (fence > 0),
    PRIMARY KEY (kind, resource_id)
);

CREATE TABLE IF NOT EXISTS s03.claim_binding (
    binding_id text PRIMARY KEY,
    kind text NOT NULL,
    resource_id text NOT NULL,
    job_id text NOT NULL,
    queue_epoch bigint NOT NULL CHECK (queue_epoch > 0),
    operation_id text NOT NULL,
    input_hash char(64) NOT NULL,
    worker_id text NOT NULL,
    resource_fence bigint NOT NULL CHECK (resource_fence > 0),
    not_after timestamptz NOT NULL,
    request_hash char(64) NOT NULL,
    state text NOT NULL DEFAULT 'active' CHECK (state IN ('active','revoked')),
    revocation_id text UNIQUE,
    revoked_at timestamptz,
    barrier jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (job_id, queue_epoch),
    UNIQUE (kind, resource_id, resource_fence),
    CHECK ((state='revoked' AND revocation_id IS NOT NULL AND revoked_at IS NOT NULL AND barrier IS NOT NULL)
        OR (state='active' AND revocation_id IS NULL AND revoked_at IS NULL AND barrier IS NULL))
);
CREATE INDEX IF NOT EXISTS claim_binding_resource_lookup
    ON s03.claim_binding(kind, resource_id, not_after DESC);

CREATE TABLE IF NOT EXISTS s03.claim_renewal (
    binding_id text NOT NULL REFERENCES s03.claim_binding(binding_id),
    renewal_id text NOT NULL,
    request_hash char(64) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (binding_id, renewal_id)
);

CREATE TABLE IF NOT EXISTS s03.claim_revocation (
    binding_id text NOT NULL REFERENCES s03.claim_binding(binding_id),
    revocation_id text NOT NULL,
    request_hash char(64) NOT NULL,
    reply jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (binding_id, revocation_id)
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='s03.resource_fence'::regclass
                   AND conname='resource_fence_safe_integer') THEN
        ALTER TABLE s03.resource_fence
            ADD CONSTRAINT resource_fence_safe_integer CHECK (fence <= 9007199254740991);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='s03.claim_binding'::regclass
                   AND conname='claim_binding_safe_fence') THEN
        ALTER TABLE s03.claim_binding
            ADD CONSTRAINT claim_binding_safe_fence CHECK (resource_fence <= 9007199254740991);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS s03.claim_event (
    sequence bigserial PRIMARY KEY,
    binding_id text NOT NULL REFERENCES s03.claim_binding(binding_id),
    kind text NOT NULL,
    resource_id text NOT NULL,
    job_id text NOT NULL,
    queue_epoch bigint NOT NULL,
    resource_fence bigint NOT NULL CHECK (resource_fence BETWEEN 1 AND 9007199254740991),
    action text NOT NULL CHECK (action IN ('bind','renew','revoke')),
    actor_role text NOT NULL,
    actor_subject text NOT NULL,
    request_hash char(64) NOT NULL,
    request jsonb NOT NULL,
    reply jsonb NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS claim_event_binding_cursor
    ON s03.claim_event(binding_id, sequence);

CREATE TABLE IF NOT EXISTS s03.effect_allowance (
    effect_id text PRIMARY KEY,
    job_id text NOT NULL,
    task_type text NOT NULL,
    task_event_id text NOT NULL REFERENCES s03.outbox_event(event_id),
    task_snapshot_hash char(64) NOT NULL,
    task_snapshot jsonb NOT NULL,
    kind text NOT NULL,
    step text NOT NULL,
    step_index smallint NOT NULL CHECK (step_index BETWEEN 0 AND 255),
    resource_kind text NOT NULL,
    resource_id text NOT NULL,
    parent_operation_id text NOT NULL,
    parent_input_hash char(64) NOT NULL,
    operation_id text NOT NULL,
    input_hash char(64) NOT NULL,
    grant_binding_id text NOT NULL REFERENCES s03.claim_binding(binding_id),
    queue_epoch bigint NOT NULL CHECK (queue_epoch > 0),
    resource_fence bigint NOT NULL CHECK (resource_fence BETWEEN 1 AND 9007199254740991),
    executor_role text NOT NULL,
    executor_identity text NOT NULL,
    request_hash char(64) NOT NULL,
    permit_not_after timestamptz NOT NULL,
    permit_token_hash char(64) NOT NULL,
    state text NOT NULL CHECK (state IN ('prepared','consumed','recorded','reconciled')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    consumed_at timestamptz,
    outcome jsonb,
    result_id text,
    recorded_at timestamptz,
    decision text,
    evidence jsonb,
    audit_id text,
    UNIQUE (job_id, step, step_index),
    CHECK ((state='prepared' AND consumed_at IS NULL AND outcome IS NULL AND result_id IS NULL)
        OR (state IN ('consumed','recorded','reconciled') AND consumed_at IS NOT NULL)),
    CHECK ((state IN ('prepared','consumed') AND outcome IS NULL AND result_id IS NULL AND recorded_at IS NULL)
        OR (state='recorded' AND outcome IS NOT NULL AND result_id IS NOT NULL AND recorded_at IS NOT NULL)
        OR (state='reconciled' AND decision IN ('confirmed','proven_absent') AND evidence IS NOT NULL AND audit_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS effect_allowance_resource_cursor
    ON s03.effect_allowance(resource_kind, resource_id, created_at, effect_id);

CREATE TABLE IF NOT EXISTS s03.effect_event (
    sequence bigserial PRIMARY KEY,
    effect_id text NOT NULL REFERENCES s03.effect_allowance(effect_id),
    action text NOT NULL CHECK (action IN ('begin','consume','record','late_evidence','reconcile')),
    actor_role text NOT NULL,
    actor_subject text NOT NULL,
    request_hash char(64) NOT NULL,
    request jsonb NOT NULL,
    reply jsonb NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS effect_event_job_cursor
    ON s03.effect_event(effect_id, sequence);

CREATE OR REPLACE FUNCTION s03.reject_ledger_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'S03_APPEND_ONLY_LEDGER';
END;
$$;

DROP TRIGGER IF EXISTS claim_event_append_only ON s03.claim_event;
CREATE TRIGGER claim_event_append_only
    BEFORE UPDATE OR DELETE ON s03.claim_event
    FOR EACH ROW EXECUTE FUNCTION s03.reject_ledger_mutation();

DROP TRIGGER IF EXISTS effect_event_append_only ON s03.effect_event;
CREATE TRIGGER effect_event_append_only
    BEFORE UPDATE OR DELETE ON s03.effect_event
    FOR EACH ROW EXECUTE FUNCTION s03.reject_ledger_mutation();
