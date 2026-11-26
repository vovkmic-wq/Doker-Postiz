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
