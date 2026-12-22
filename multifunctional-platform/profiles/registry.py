"""PostgreSQL registry for immutable profiles and audited poll-only activation.

This module is deliberately independent of the legacy science API. Profile
revisions remain paused/manual; a separate CAS journal can authorize source
polling only. It never provisions or sends work. The caller owns the connection
and must use the dedicated control database.
"""

from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from typing import Any
import uuid

from validate_profiles import validate_profile


DDL = """
CREATE TABLE IF NOT EXISTS editorial_control.instances (
    instance_id text PRIMARY KEY,
    profile_id text NOT NULL,
    current_revision text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.profile_revisions (
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    revision text NOT NULL,
    config jsonb NOT NULL,
    actor text NOT NULL,
    command_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, revision),
    UNIQUE (command_id)
);
CREATE TABLE IF NOT EXISTS editorial_control.commands (
    command_id uuid PRIMARY KEY,
    instance_id text NOT NULL,
    expected_revision text,
    resulting_revision text NOT NULL,
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.target_bindings (
    platform text NOT NULL CHECK (platform IN ('max', 'telegram')),
    target_id text NOT NULL,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    command_id uuid NOT NULL,
    bound_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (platform, target_id),
    UNIQUE (command_id)
);
CREATE TABLE IF NOT EXISTS editorial_control.target_binding_commands (
    command_id uuid PRIMARY KEY,
    platform text NOT NULL,
    target_id text NOT NULL,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.profile_activation_state (
    instance_id text PRIMARY KEY REFERENCES editorial_control.instances(instance_id),
    activation_revision bigint NOT NULL CHECK (activation_revision >= 1),
    profile_revision text NOT NULL CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    state text NOT NULL CHECK (state IN ('paused', 'polling')),
    source_ids jsonb NOT NULL CHECK (
      CASE WHEN jsonb_typeof(source_ids)='array' THEN
        (state='paused' AND source_ids='[]'::jsonb)
        OR (state='polling' AND jsonb_array_length(source_ids)>0)
      ELSE false END
    ),
    plan_sha256 text NOT NULL CHECK (plan_sha256 ~ '^[a-f0-9]{64}$'),
    actor text NOT NULL,
    command_id uuid NOT NULL UNIQUE,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.profile_activation_events (
    command_id uuid PRIMARY KEY,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    expected_activation_revision bigint NOT NULL CHECK (expected_activation_revision >= 0),
    resulting_activation_revision bigint NOT NULL CHECK (resulting_activation_revision >= 1),
    profile_revision text NOT NULL CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    state text NOT NULL CHECK (state IN ('paused', 'polling')),
    plan_sha256 text NOT NULL CHECK (plan_sha256 ~ '^[a-f0-9]{64}$'),
    plan jsonb NOT NULL,
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (instance_id, resulting_activation_revision),
    CHECK (jsonb_typeof(plan)='object' AND plan->>'state'=state
           AND plan->>'plan_sha256'=plan_sha256)
);
CREATE OR REPLACE FUNCTION editorial_control.reject_activation_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'PROFILE_ACTIVATION_HISTORY_IMMUTABLE';
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'profile_activation_events_immutable'
                   AND tgrelid = 'editorial_control.profile_activation_events'::regclass) THEN
        CREATE TRIGGER profile_activation_events_immutable
        BEFORE UPDATE OR DELETE ON editorial_control.profile_activation_events
        FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_activation_event_mutation();
    END IF;
END;
$$;
"""
POLL_LEASE_DDL = """
CREATE TABLE IF NOT EXISTS editorial_control.poll_role_instances (
    role_name name PRIMARY KEY,
    instance_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON editorial_control.poll_role_instances FROM PUBLIC;
CREATE OR REPLACE FUNCTION editorial_control.current_instance_id()
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
    SELECT instance_id::text FROM editorial_control.api_role_instances
      WHERE role_name=session_user::name
    UNION ALL
    SELECT instance_id::text FROM editorial_control.poll_role_instances
      WHERE role_name=session_user::name
    LIMIT 1
$$;
REVOKE ALL ON FUNCTION editorial_control.current_instance_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION editorial_control.current_instance_id() TO PUBLIC;
CREATE TABLE IF NOT EXISTS editorial_control.source_poll_leases (
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    poll_id uuid NOT NULL,
    source_id text NOT NULL,
    activation_revision bigint NOT NULL CHECK (activation_revision >= 1),
    profile_revision text NOT NULL CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    state text NOT NULL CHECK (state IN ('active', 'committed', 'aborted')),
    outcome text CHECK (outcome IN ('success', 'failure', 'not_modified', 'aborted')),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    PRIMARY KEY (instance_id, poll_id),
    CHECK ((state='active' AND outcome IS NULL AND completed_at IS NULL)
        OR (state='committed' AND outcome IN ('success', 'failure', 'not_modified')
            AND completed_at IS NOT NULL)
        OR (state='aborted' AND outcome='aborted' AND completed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS source_poll_leases_active
    ON editorial_control.source_poll_leases(instance_id, source_id, created_at) WHERE state='active';
CREATE TABLE IF NOT EXISTS editorial_control.source_poll_lease_events (
    event_id uuid PRIMARY KEY,
    instance_id text NOT NULL,
    poll_id uuid NOT NULL,
    state text NOT NULL CHECK (state IN ('active', 'committed', 'aborted')),
    outcome text CHECK (outcome IN ('success', 'failure', 'not_modified', 'aborted')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((state='active' AND outcome IS NULL)
        OR (state='committed' AND outcome IN ('success', 'failure', 'not_modified'))
        OR (state='aborted' AND outcome='aborted')),
    FOREIGN KEY (instance_id, poll_id)
        REFERENCES editorial_control.source_poll_leases(instance_id, poll_id)
);
CREATE TABLE IF NOT EXISTS editorial_control.source_poll_pause_requests (
    command_id uuid PRIMARY KEY,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    expected_profile_revision text NOT NULL CHECK (expected_profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    expected_activation_revision bigint NOT NULL CHECK (expected_activation_revision >= 0),
    actor text NOT NULL,
    state text NOT NULL CHECK (state IN ('pending', 'completed')),
    resulting_activation_revision bigint,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((state='pending' AND resulting_activation_revision IS NULL)
        OR (state='completed' AND resulting_activation_revision IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS source_poll_one_pending_pause
    ON editorial_control.source_poll_pause_requests(instance_id) WHERE state='pending';
CREATE TABLE IF NOT EXISTS editorial_control.source_poll_pause_events (
    event_id uuid PRIMARY KEY,
    command_id uuid NOT NULL,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    event text NOT NULL CHECK (event IN ('requested', 'completed')),
    expected_profile_revision text NOT NULL CHECK (expected_profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    expected_activation_revision bigint NOT NULL CHECK (expected_activation_revision >= 0),
    resulting_activation_revision bigint,
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((event='requested' AND resulting_activation_revision IS NULL)
        OR (event='completed' AND resulting_activation_revision IS NOT NULL)),
    FOREIGN KEY (command_id) REFERENCES editorial_control.source_poll_pause_requests(command_id)
);
CREATE OR REPLACE FUNCTION editorial_control.create_source_poll_lease(
    p_event_id uuid, p_instance_id text, p_poll_id uuid, p_source_id text,
    p_activation_revision bigint, p_profile_revision text
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
BEGIN
    scoped_instance := editorial_control.current_instance_id();
    IF scoped_instance IS NULL OR scoped_instance <> p_instance_id THEN
        RAISE EXCEPTION 'POLL_LEASE_SCOPE_DENIED';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(p_instance_id, 0));
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_pause_requests
               WHERE instance_id=p_instance_id AND state='pending') THEN
        RETURN 'pause_pending';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM editorial_control.profile_activation_state a
        WHERE a.instance_id=p_instance_id AND a.state='polling'
          AND a.activation_revision=p_activation_revision
          AND a.profile_revision=p_profile_revision AND a.source_ids @> jsonb_build_array(p_source_id)
    ) THEN
        RETURN 'activation_changed';
    END IF;
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases
               WHERE instance_id=p_instance_id AND source_id=p_source_id AND state='active') THEN
        RETURN 'lease_unknown';
    END IF;
    INSERT INTO editorial_control.source_poll_leases
        (instance_id,poll_id,source_id,activation_revision,profile_revision,state)
    VALUES (p_instance_id,p_poll_id,p_source_id,p_activation_revision,p_profile_revision,'active');
    INSERT INTO editorial_control.source_poll_lease_events
        (event_id,instance_id,poll_id,state) VALUES (p_event_id,p_instance_id,p_poll_id,'active');
    RETURN 'leased';
END;
$$;
CREATE OR REPLACE FUNCTION editorial_control.finish_source_poll_lease(
    p_event_id uuid, p_instance_id text, p_poll_id uuid, p_outcome text
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
    lease_state text;
    lease_outcome text;
    terminal_state text;
BEGIN
    scoped_instance := editorial_control.current_instance_id();
    IF scoped_instance IS NULL OR scoped_instance <> p_instance_id THEN
        RAISE EXCEPTION 'POLL_LEASE_SCOPE_DENIED';
    END IF;
    IF p_outcome NOT IN ('success','failure','not_modified','aborted') THEN
        RAISE EXCEPTION 'POLL_LEASE_OUTCOME_INVALID';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(p_instance_id, 0));
    SELECT state,outcome INTO lease_state,lease_outcome
      FROM editorial_control.source_poll_leases
      WHERE instance_id=p_instance_id AND poll_id=p_poll_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'POLL_LEASE_UNKNOWN'; END IF;
    terminal_state := CASE WHEN p_outcome='aborted' THEN 'aborted' ELSE 'committed' END;
    IF lease_state IN ('committed','aborted') THEN
        IF lease_outcome <> p_outcome THEN RAISE EXCEPTION 'POLL_LEASE_OUTCOME_CONFLICT'; END IF;
        RETURN lease_state;
    END IF;
    UPDATE editorial_control.source_poll_leases
       SET state=terminal_state,outcome=p_outcome,completed_at=now()
     WHERE instance_id=p_instance_id AND poll_id=p_poll_id AND state='active';
    IF NOT FOUND THEN RAISE EXCEPTION 'POLL_LEASE_STATE_CONFLICT'; END IF;
    INSERT INTO editorial_control.source_poll_lease_events
        (event_id,instance_id,poll_id,state,outcome)
    VALUES (p_event_id,p_instance_id,p_poll_id,terminal_state,p_outcome);
    RETURN terminal_state;
END;
$$;
CREATE OR REPLACE FUNCTION editorial_control.request_source_poll_pause(
    p_event_id uuid, p_command_id uuid, p_instance_id text,
    p_profile_revision text, p_activation_revision bigint, p_actor text
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
BEGIN
    scoped_instance := editorial_control.current_instance_id();
    IF scoped_instance IS NULL OR scoped_instance <> p_instance_id THEN
        RAISE EXCEPTION 'POLL_PAUSE_SCOPE_DENIED';
    END IF;
    INSERT INTO editorial_control.source_poll_pause_requests
        (command_id,instance_id,expected_profile_revision,expected_activation_revision,actor,state)
    VALUES (p_command_id,p_instance_id,p_profile_revision,p_activation_revision,p_actor,'pending');
    INSERT INTO editorial_control.source_poll_pause_events
        (event_id,command_id,instance_id,event,expected_profile_revision,
         expected_activation_revision,actor)
    VALUES (p_event_id,p_command_id,p_instance_id,'requested',p_profile_revision,
            p_activation_revision,p_actor);
END;
$$;
CREATE OR REPLACE FUNCTION editorial_control.complete_source_poll_pause(
    p_event_id uuid, p_command_id uuid, p_instance_id text, p_resulting_revision bigint
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
    request_row editorial_control.source_poll_pause_requests%ROWTYPE;
BEGIN
    scoped_instance := editorial_control.current_instance_id();
    IF scoped_instance IS NULL OR scoped_instance <> p_instance_id THEN
        RAISE EXCEPTION 'POLL_PAUSE_SCOPE_DENIED';
    END IF;
    SELECT * INTO request_row FROM editorial_control.source_poll_pause_requests
     WHERE command_id=p_command_id AND instance_id=p_instance_id FOR UPDATE;
    IF NOT FOUND OR request_row.state <> 'pending' THEN
        RAISE EXCEPTION 'POLL_PAUSE_REQUEST_STATE_CONFLICT';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM editorial_control.profile_activation_events
        WHERE command_id=p_command_id AND instance_id=p_instance_id
          AND state='paused' AND resulting_activation_revision=p_resulting_revision
          AND profile_revision=request_row.expected_profile_revision
          AND expected_activation_revision=request_row.expected_activation_revision
          AND actor=request_row.actor
    ) THEN
        RAISE EXCEPTION 'POLL_PAUSE_EVENT_MISSING';
    END IF;
    UPDATE editorial_control.source_poll_pause_requests
       SET state='completed',resulting_activation_revision=p_resulting_revision,updated_at=now()
     WHERE command_id=p_command_id AND state='pending';
    INSERT INTO editorial_control.source_poll_pause_events
        (event_id,command_id,instance_id,event,expected_profile_revision,
         expected_activation_revision,resulting_activation_revision,actor)
    VALUES (p_event_id,p_command_id,p_instance_id,'completed',
            request_row.expected_profile_revision,request_row.expected_activation_revision,
            p_resulting_revision,request_row.actor);
END;
$$;
REVOKE ALL ON FUNCTION editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION editorial_control.finish_source_poll_lease(uuid,text,uuid,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION editorial_control.request_source_poll_pause(uuid,uuid,text,text,bigint,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION editorial_control.complete_source_poll_pause(uuid,uuid,text,bigint) FROM PUBLIC;
"""
SCHEMA_VERSION = 9
SCHEMA_V1_DDL_SHA256 = "aab68fee9018c137d77ca1c7eaf6bd32938673308d420074b1a78ae86d637fd2"
SCHEMA_V2_DDL_SHA256 = "fa9514cec9c0f97d1282516c3cda803b503193ac97240c0bd5cebc1a8d583d8b"
SCHEMA_V3_DDL_SHA256 = "8413962609051ba9344e3d57f0b99a4cc19e8c8726c75b61777dca608486779f"
# Historical source hashes are immutable migration contracts. PostgreSQL 16
# cannot compile the v6/v7 JSONB validation functions, so v8 migrates directly
# from these pinned states using corrected DDL below.
SCHEMA_V5_DDL_SHA256 = "8b9aed55b553fd0aef8e65211fa61e522a14f94961230a891cb32882d95d5068"
SCHEMA_V6_DDL_SHA256 = "7afd4345bbf183d33c877006b1632494f680215f0e029c87142005f306958f76"
SCHEMA_V7_DDL_SHA256 = "40dcaadb49adeffd8092db5248f9208db0d5bb2d5ffaf2e6c16320286065f837"
SCHEMA_META_DDL = """
CREATE SCHEMA IF NOT EXISTS editorial_control;
CREATE TABLE IF NOT EXISTS editorial_control.schema_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version integer NOT NULL,
    ddl_sha256 text NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
"""

SAFE_DATABASE_DSN_KEYS = frozenset({
    "host", "port", "dbname", "user", "password", "sslmode", "sslrootcert",
    "sslcert", "sslkey", "sslpassword", "sslcrl", "sslcrldir",
    "ssl_min_protocol_version", "ssl_max_protocol_version", "connect_timeout",
    "application_name", "channel_binding", "gssencmode",
})

INSTANCE_RLS_DDL = """
CREATE TABLE IF NOT EXISTS editorial_control.api_role_instances (
    role_name name PRIMARY KEY,
    instance_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE FUNCTION editorial_control.current_instance_id()
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
    SELECT instance_id::text FROM editorial_control.api_role_instances
    WHERE role_name = session_user::name
$$;
CREATE OR REPLACE FUNCTION editorial_control.reject_immutable_registry_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'PROFILE_REGISTRY_HISTORY_IMMUTABLE';
END;
$$;
REVOKE ALL ON editorial_control.api_role_instances FROM PUBLIC;
REVOKE ALL ON FUNCTION editorial_control.current_instance_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION editorial_control.reject_immutable_registry_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION editorial_control.current_instance_id() TO PUBLIC;
GRANT USAGE ON SCHEMA editorial_control TO PUBLIC;

ALTER TABLE editorial_control.instances ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.instances FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.instances;
CREATE POLICY instance_scope ON editorial_control.instances
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.profile_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.profile_revisions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.profile_revisions;
CREATE POLICY instance_scope ON editorial_control.profile_revisions
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.commands ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.commands FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.commands;
CREATE POLICY instance_scope ON editorial_control.commands
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.target_bindings ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.target_bindings FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.target_bindings;
CREATE POLICY instance_scope ON editorial_control.target_bindings
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.target_binding_commands ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.target_binding_commands FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.target_binding_commands;
CREATE POLICY instance_scope ON editorial_control.target_binding_commands
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.profile_activation_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.profile_activation_state FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.profile_activation_state;
CREATE POLICY instance_scope ON editorial_control.profile_activation_state
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.profile_activation_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.profile_activation_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.profile_activation_events;
CREATE POLICY instance_scope ON editorial_control.profile_activation_events
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());

DROP TRIGGER IF EXISTS immutable_history ON editorial_control.profile_revisions;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.profile_revisions
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
DROP TRIGGER IF EXISTS immutable_history ON editorial_control.commands;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.commands
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
DROP TRIGGER IF EXISTS immutable_history ON editorial_control.target_bindings;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.target_bindings
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
DROP TRIGGER IF EXISTS immutable_history ON editorial_control.target_binding_commands;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.target_binding_commands
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
DROP TRIGGER IF EXISTS immutable_history ON editorial_control.profile_activation_events;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.profile_activation_events
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
"""

POLL_LEASE_RLS_DDL = """
ALTER TABLE editorial_control.source_poll_leases ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.source_poll_leases FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.source_poll_leases;
CREATE POLICY instance_scope ON editorial_control.source_poll_leases
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.source_poll_lease_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.source_poll_lease_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.source_poll_lease_events;
CREATE POLICY instance_scope ON editorial_control.source_poll_lease_events
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.source_poll_pause_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.source_poll_pause_requests FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.source_poll_pause_requests;
CREATE POLICY instance_scope ON editorial_control.source_poll_pause_requests
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
ALTER TABLE editorial_control.source_poll_pause_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_control.source_poll_pause_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS instance_scope ON editorial_control.source_poll_pause_events;
CREATE POLICY instance_scope ON editorial_control.source_poll_pause_events
    USING (instance_id = editorial_control.current_instance_id())
    WITH CHECK (instance_id = editorial_control.current_instance_id());
DROP TRIGGER IF EXISTS immutable_history ON editorial_control.source_poll_lease_events;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.source_poll_lease_events
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
DROP TRIGGER IF EXISTS immutable_history ON editorial_control.source_poll_pause_events;
CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON editorial_control.source_poll_pause_events
    FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_immutable_registry_mutation();
"""

# Keep the v4 schema digest stable: this additive migration introduces a
# control-plane identity for D12 readers without granting poll lease functions.
POLL_METRICS_ROLE_DDL = """
CREATE TABLE IF NOT EXISTS editorial_control.metrics_role_instances (
    role_name name PRIMARY KEY,
    instance_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON editorial_control.metrics_role_instances FROM PUBLIC;
CREATE OR REPLACE FUNCTION editorial_control.current_instance_id()
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
    WITH mappings(instance_id) AS (
        SELECT instance_id FROM editorial_control.api_role_instances
          WHERE role_name=session_user::name
        UNION ALL
        SELECT instance_id FROM editorial_control.poll_role_instances
          WHERE role_name=session_user::name
        UNION ALL
        SELECT instance_id FROM editorial_control.metrics_role_instances
          WHERE role_name=session_user::name
    )
    SELECT CASE WHEN count(DISTINCT instance_id)=1 THEN min(instance_id)::text ELSE NULL END
      FROM mappings
$$;
REVOKE ALL ON FUNCTION editorial_control.current_instance_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION editorial_control.current_instance_id() TO PUBLIC;
"""

# Additive v5 -> v6 contract. Historical lease events retain NULL here; every
# new poll-worker lease goes through the receipt-bearing overload below.
POLL_ADMISSION_RECEIPT_DDL = """
ALTER TABLE editorial_control.source_poll_lease_events
    ADD COLUMN IF NOT EXISTS admission_receipt jsonb;
ALTER TABLE editorial_control.source_poll_lease_events
    DROP CONSTRAINT IF EXISTS source_poll_lease_admission_receipt_shape;
ALTER TABLE editorial_control.source_poll_lease_events
    ADD CONSTRAINT source_poll_lease_admission_receipt_shape
    CHECK (admission_receipt IS NULL OR jsonb_typeof(admission_receipt)='object');
CREATE OR REPLACE FUNCTION editorial_control.create_source_poll_lease(
    p_event_id uuid, p_instance_id text, p_poll_id uuid, p_source_id text,
    p_activation_revision bigint, p_profile_revision text, p_admission_receipt jsonb
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
    receipt_keys integer;
BEGIN
    scoped_instance := editorial_control.current_instance_id();
    IF scoped_instance IS NULL OR scoped_instance <> p_instance_id THEN
        RAISE EXCEPTION 'POLL_LEASE_SCOPE_DENIED';
    END IF;
    IF p_admission_receipt IS NULL OR jsonb_typeof(p_admission_receipt) <> 'object' THEN
        RAISE EXCEPTION 'POLL_ADMISSION_RECEIPT_INVALID';
    END IF;
    receipt_keys := jsonb_object_length(p_admission_receipt);
    IF receipt_keys NOT IN (10, 11)
       OR p_admission_receipt - ARRAY[
            'allowed','state','reason_code','policy_id','policy_revision',
            'policy_sha256','snapshot_sha256','ready_sha256',
            'operation','profile','instance_id'
          ] <> '{}'::jsonb
       OR (p_admission_receipt->'allowed') IS DISTINCT FROM 'true'::jsonb
       OR jsonb_typeof(p_admission_receipt->'state') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'state' NOT IN ('allowed','warning')
       OR jsonb_typeof(p_admission_receipt->'reason_code') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'reason_code' <> CASE
            WHEN p_admission_receipt->>'state'='allowed' THEN 'STORAGE_ADMISSION_ALLOWED'
            ELSE 'STORAGE_ADMISSION_WARNING' END
       OR jsonb_typeof(p_admission_receipt->'operation') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'operation' <> 'new_collection'
       OR jsonb_typeof(p_admission_receipt->'profile') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'profile' <> 'news'
       OR jsonb_typeof(p_admission_receipt->'instance_id') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'instance_id' <> p_instance_id
       OR jsonb_typeof(p_admission_receipt->'policy_id') IS DISTINCT FROM 'string'
       OR coalesce(p_admission_receipt->>'policy_id','') = ''
       OR jsonb_typeof(p_admission_receipt->'policy_revision') IS DISTINCT FROM 'number'
       OR (p_admission_receipt->>'policy_revision') !~ '^[1-9][0-9]{0,18}$'
       OR jsonb_typeof(p_admission_receipt->'policy_sha256') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'policy_sha256' !~ '^[a-f0-9]{64}$'
       OR jsonb_typeof(p_admission_receipt->'snapshot_sha256') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'snapshot_sha256' !~ '^[a-f0-9]{64}$'
       OR (p_admission_receipt ? 'ready_sha256') <> (receipt_keys=11)
       OR (p_admission_receipt ? 'ready_sha256'
           AND (jsonb_typeof(p_admission_receipt->'ready_sha256') IS DISTINCT FROM 'string'
                OR p_admission_receipt->>'ready_sha256' !~ '^[a-f0-9]{64}$')) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_RECEIPT_INVALID';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(p_instance_id, 0));
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_pause_requests
               WHERE instance_id=p_instance_id AND state='pending') THEN
        RETURN 'pause_pending';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM editorial_control.profile_activation_state a
        WHERE a.instance_id=p_instance_id AND a.state='polling'
          AND a.activation_revision=p_activation_revision
          AND a.profile_revision=p_profile_revision AND a.source_ids @> jsonb_build_array(p_source_id)
    ) THEN
        RETURN 'activation_changed';
    END IF;
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases
               WHERE instance_id=p_instance_id AND source_id=p_source_id AND state='active') THEN
        RETURN 'lease_unknown';
    END IF;
    INSERT INTO editorial_control.source_poll_leases
        (instance_id,poll_id,source_id,activation_revision,profile_revision,state)
    VALUES (p_instance_id,p_poll_id,p_source_id,p_activation_revision,p_profile_revision,'active');
    INSERT INTO editorial_control.source_poll_lease_events
        (event_id,instance_id,poll_id,state,admission_receipt)
    VALUES (p_event_id,p_instance_id,p_poll_id,'active',p_admission_receipt);
    RETURN 'leased';
END;
$$;
REVOKE ALL ON FUNCTION editorial_control.create_source_poll_lease(
    uuid,text,uuid,text,bigint,text,jsonb) FROM PUBLIC;
"""


def _replace_contract_fragment(source: str, old: str, new: str) -> str:
    """Apply one explicit additive schema-contract correction to a snapshot."""
    if source.count(old) != 1:
        raise RuntimeError("REGISTRY_DDL_SNAPSHOT_FRAGMENT_MISMATCH")
    return source.replace(old, new, 1)


# Keep POLL_ADMISSION_RECEIPT_DDL byte-for-byte as the v6 migration snapshot.
# Its live replacement is v8: count jsonb_object_keys (there is no
# jsonb_object_length in PostgreSQL 16) and parenthesize CASE expressions in
# PL/pgSQL conditions.
POLL_ADMISSION_RECEIPT_DDL_V8 = _replace_contract_fragment(
    _replace_contract_fragment(
        POLL_ADMISSION_RECEIPT_DDL,
        "receipt_keys := jsonb_object_length(p_admission_receipt);",
        "SELECT count(*) INTO receipt_keys FROM jsonb_object_keys(p_admission_receipt);",
    ),
    "p_admission_receipt->>'reason_code' <> CASE\n"
    "            WHEN p_admission_receipt->>'state'='allowed' THEN 'STORAGE_ADMISSION_ALLOWED'\n"
    "            ELSE 'STORAGE_ADMISSION_WARNING' END",
    "p_admission_receipt->>'reason_code' <> (CASE\n"
    "            WHEN p_admission_receipt->>'state'='allowed' THEN 'STORAGE_ADMISSION_ALLOWED'\n"
    "            ELSE 'STORAGE_ADMISSION_WARNING' END)",
)

# Additive v6 -> v7 issuer trust boundary. Assertions have no runtime table
# grants; only the separately provisioned issuer SECURITY DEFINER function can
# create them, and only the poll lease function can consume them. The stored
# JSONB receipt is the authoritative value; no hash-only trust claim is made.
POLL_ADMISSION_ASSERTION_DDL = """
CREATE TABLE IF NOT EXISTS editorial_control.poll_admission_issuer_role_instances (
    role_name name PRIMARY KEY,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.poll_admission_assertions (
    assertion_id uuid PRIMARY KEY,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    request_id uuid NOT NULL,
    poll_id uuid NOT NULL,
    reissue_of uuid REFERENCES editorial_control.poll_admission_assertions(assertion_id),
    source_id text NOT NULL,
    activation_revision bigint NOT NULL CHECK (activation_revision >= 1),
    profile_revision text NOT NULL CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    operation text NOT NULL CHECK (operation='new_collection'),
    profile text NOT NULL CHECK (profile='news'),
    admission_receipt jsonb NOT NULL CHECK (jsonb_typeof(admission_receipt)='object'),
    issued_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    expired_at timestamptz,
    UNIQUE(instance_id, request_id),
    CHECK (expires_at > issued_at AND expires_at <= issued_at + interval '2 minutes'),
    CHECK (consumed_at IS NULL OR consumed_at >= issued_at),
    CHECK (expired_at IS NULL OR expired_at >= expires_at),
    CHECK (consumed_at IS NULL OR expired_at IS NULL)
);
REVOKE ALL ON editorial_control.poll_admission_issuer_role_instances FROM PUBLIC;
REVOKE ALL ON editorial_control.poll_admission_assertions FROM PUBLIC;
CREATE OR REPLACE FUNCTION editorial_control.reject_poll_assertion_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_IMMUTABLE'; END IF;
    IF (to_jsonb(NEW) - ARRAY['consumed_at','expired_at'])
           IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['consumed_at','expired_at'])
       OR (OLD.consumed_at IS NOT NULL AND NEW.consumed_at IS DISTINCT FROM OLD.consumed_at)
       OR (OLD.consumed_at IS NULL AND NEW.consumed_at IS NOT NULL
           AND NEW.consumed_at < OLD.issued_at) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_IMMUTABLE';
    END IF;
    IF (OLD.expired_at IS NOT NULL AND NEW.expired_at IS DISTINCT FROM OLD.expired_at)
       OR (OLD.expired_at IS NULL AND NEW.expired_at IS NOT NULL
           AND NEW.expired_at < OLD.expires_at)
       OR (OLD.consumed_at IS NULL AND NEW.consumed_at IS NOT NULL
           AND OLD.expired_at IS NULL AND NEW.expired_at IS NOT NULL) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS poll_admission_assertions_immutable
    ON editorial_control.poll_admission_assertions;
CREATE TRIGGER poll_admission_assertions_immutable
BEFORE UPDATE OR DELETE ON editorial_control.poll_admission_assertions
FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_poll_assertion_mutation();
CREATE OR REPLACE FUNCTION editorial_control.reject_poll_lease_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'POLL_LEASE_EVENT_IMMUTABLE';
END;
$$;
DROP TRIGGER IF EXISTS source_poll_lease_events_immutable
    ON editorial_control.source_poll_lease_events;
CREATE TRIGGER source_poll_lease_events_immutable
BEFORE UPDATE OR DELETE ON editorial_control.source_poll_lease_events
FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_poll_lease_event_mutation();
CREATE OR REPLACE FUNCTION editorial_control.issue_source_poll_admission_assertion(
    p_request_id uuid, p_poll_id uuid, p_source_id text,
    p_activation_revision bigint, p_profile_revision text,
    p_admission_receipt jsonb, p_reissue_of uuid
) RETURNS TABLE(status text, assertion_id uuid, admission_state text,
                reason_code text) LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
    prior editorial_control.poll_admission_assertions%ROWTYPE;
    new_id uuid;
    issued timestamptz := clock_timestamp();
BEGIN
    SELECT instance_id INTO scoped_instance
      FROM editorial_control.poll_admission_issuer_role_instances
      WHERE role_name=session_user::name;
    IF scoped_instance IS NULL THEN RAISE EXCEPTION 'POLL_ADMISSION_ISSUER_SCOPE_DENIED'; END IF;
    IF p_request_id IS NULL OR p_poll_id IS NULL OR p_source_id IS NULL
       OR p_source_id !~ '^[a-z][a-z0-9-]{1,47}$'
       OR p_activation_revision IS NULL OR p_activation_revision < 1
       OR p_profile_revision IS NULL OR p_profile_revision !~ '^sha256:[a-f0-9]{64}$'
       OR p_admission_receipt IS NULL OR jsonb_typeof(p_admission_receipt) IS DISTINCT FROM 'object'
       OR jsonb_object_length(p_admission_receipt) NOT IN (10,11)
       OR p_admission_receipt - ARRAY['allowed','state','reason_code','policy_id','policy_revision',
             'policy_sha256','snapshot_sha256','ready_sha256','operation','profile','instance_id']
             IS DISTINCT FROM '{}'::jsonb
       OR jsonb_typeof(p_admission_receipt->'allowed') IS DISTINCT FROM 'boolean'
       OR p_admission_receipt->'allowed' IS DISTINCT FROM 'true'::jsonb
       OR jsonb_typeof(p_admission_receipt->'operation') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'operation' IS DISTINCT FROM 'new_collection'
       OR jsonb_typeof(p_admission_receipt->'profile') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'profile' IS DISTINCT FROM 'news'
       OR jsonb_typeof(p_admission_receipt->'instance_id') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'instance_id' IS DISTINCT FROM scoped_instance
       OR jsonb_typeof(p_admission_receipt->'state') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'state' NOT IN ('allowed','warning')
       OR jsonb_typeof(p_admission_receipt->'reason_code') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'reason_code' IS DISTINCT FROM CASE
            WHEN p_admission_receipt->>'state'='allowed' THEN 'STORAGE_ADMISSION_ALLOWED'
            ELSE 'STORAGE_ADMISSION_WARNING' END THEN
        RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_INVALID';
    END IF;
    IF jsonb_typeof(p_admission_receipt->'policy_id') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'policy_id' IS NULL OR p_admission_receipt->>'policy_id'=''
       OR jsonb_typeof(p_admission_receipt->'policy_revision') IS DISTINCT FROM 'number'
       OR (p_admission_receipt->>'policy_revision') !~ '^[1-9][0-9]{0,18}$'
       OR jsonb_typeof(p_admission_receipt->'policy_sha256') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'policy_sha256' !~ '^[a-f0-9]{64}$'
       OR jsonb_typeof(p_admission_receipt->'snapshot_sha256') IS DISTINCT FROM 'string'
       OR p_admission_receipt->>'snapshot_sha256' !~ '^[a-f0-9]{64}$'
       OR ((p_admission_receipt ? 'ready_sha256') <> (jsonb_object_length(p_admission_receipt)=11))
       OR (p_admission_receipt ? 'ready_sha256' AND
           (jsonb_typeof(p_admission_receipt->'ready_sha256') IS DISTINCT FROM 'string'
            OR p_admission_receipt->>'ready_sha256' !~ '^[a-f0-9]{64}$')) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_INVALID';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(scoped_instance || ':' || p_source_id, 0));
    SELECT * INTO prior FROM editorial_control.poll_admission_assertions a
     WHERE a.instance_id=scoped_instance AND a.request_id=p_request_id FOR UPDATE;
    IF FOUND THEN
        IF prior.poll_id<>p_poll_id OR prior.source_id<>p_source_id
           OR prior.activation_revision<>p_activation_revision
           OR prior.profile_revision<>p_profile_revision THEN
            RAISE EXCEPTION 'POLL_ADMISSION_REQUEST_ID_CONFLICT';
        END IF;
        IF prior.expired_at IS NOT NULL THEN
            RETURN QUERY SELECT 'reissue_required'::text, prior.assertion_id,
                prior.admission_receipt->>'state', prior.admission_receipt->>'reason_code';
        ELSIF prior.expires_at<=clock_timestamp() AND prior.consumed_at IS NULL THEN
            IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases l
                       WHERE l.instance_id=scoped_instance AND l.poll_id=prior.poll_id) THEN
                RETURN QUERY SELECT 'lease_unknown'::text, prior.assertion_id,
                    prior.admission_receipt->>'state', prior.admission_receipt->>'reason_code';
            ELSE
                UPDATE editorial_control.poll_admission_assertions SET expired_at=clock_timestamp()
                  WHERE assertion_id=prior.assertion_id AND expired_at IS NULL AND consumed_at IS NULL;
                RETURN QUERY SELECT 'reissue_required'::text, prior.assertion_id,
                    prior.admission_receipt->>'state', prior.admission_receipt->>'reason_code';
            END IF;
        ELSIF prior.admission_receipt IS DISTINCT FROM p_admission_receipt THEN
            RETURN QUERY SELECT 'assertion_receipt_changed'::text, prior.assertion_id,
                prior.admission_receipt->>'state', prior.admission_receipt->>'reason_code';
        ELSE
            RETURN QUERY SELECT 'issued'::text, prior.assertion_id,
                prior.admission_receipt->>'state', prior.admission_receipt->>'reason_code';
        END IF;
        RETURN;
    END IF;
    IF p_reissue_of IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM editorial_control.poll_admission_assertions parent
        WHERE parent.assertion_id=p_reissue_of AND parent.instance_id=scoped_instance
          AND parent.poll_id=p_poll_id AND parent.source_id=p_source_id
          AND parent.activation_revision=p_activation_revision
          AND parent.profile_revision=p_profile_revision AND parent.expired_at IS NOT NULL
          AND parent.consumed_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM editorial_control.source_poll_leases l
                          WHERE l.instance_id=parent.instance_id AND l.poll_id=parent.poll_id)
    ) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_REISSUE_NOT_PROVEN';
    END IF;
    IF p_reissue_of IS NULL AND EXISTS (
        SELECT 1 FROM editorial_control.poll_admission_assertions old
        WHERE old.instance_id=scoped_instance AND old.poll_id=p_poll_id
    ) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_REISSUE_REQUIRED';
    END IF;
    IF p_reissue_of IS NOT NULL AND EXISTS (
        SELECT 1 FROM editorial_control.poll_admission_assertions child
        WHERE child.instance_id=scoped_instance AND child.reissue_of=p_reissue_of
    ) THEN
        RAISE EXCEPTION 'POLL_ADMISSION_REISSUE_CONFLICT';
    END IF;
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases l
               WHERE l.instance_id=scoped_instance AND l.poll_id=p_poll_id) THEN
        RETURN QUERY SELECT 'lease_unknown'::text, NULL::uuid, NULL::text, NULL::text;
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases l
               WHERE l.instance_id=scoped_instance AND l.source_id=p_source_id AND l.state='active')
       OR EXISTS (SELECT 1 FROM editorial_control.poll_admission_assertions a
                  WHERE a.instance_id=scoped_instance AND a.source_id=p_source_id
                    AND a.consumed_at IS NULL AND a.expired_at IS NULL) THEN
        RETURN QUERY SELECT 'source_busy'::text, NULL::uuid, NULL::text, NULL::text;
        RETURN;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM editorial_control.profile_activation_state a
        WHERE a.instance_id=scoped_instance AND a.state='polling'
          AND a.activation_revision=p_activation_revision
          AND a.profile_revision=p_profile_revision AND a.source_ids @> jsonb_build_array(p_source_id)
    ) THEN
        RETURN QUERY SELECT 'activation_changed'::text, NULL::uuid, NULL::text, NULL::text;
        RETURN;
    END IF;
    new_id := p_request_id;
    INSERT INTO editorial_control.poll_admission_assertions(
        assertion_id,instance_id,request_id,poll_id,reissue_of,source_id,activation_revision,
        profile_revision,operation,profile,admission_receipt,
        issued_at,expires_at)
    VALUES (new_id,scoped_instance,p_request_id,p_poll_id,p_reissue_of,p_source_id,p_activation_revision,
        p_profile_revision,'new_collection','news',p_admission_receipt,
        issued,issued + interval '60 seconds');
    RETURN QUERY SELECT 'issued'::text, new_id,
        p_admission_receipt->>'state', p_admission_receipt->>'reason_code';
END;
$$;
CREATE OR REPLACE FUNCTION editorial_control.create_source_poll_lease(
    p_event_id uuid, p_instance_id text, p_poll_id uuid, p_source_id text,
    p_activation_revision bigint, p_profile_revision text, p_assertion_id uuid
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, editorial_control AS $$
DECLARE
    scoped_instance text;
    admission editorial_control.poll_admission_assertions%ROWTYPE;
    prior_state text;
BEGIN
    scoped_instance := editorial_control.current_instance_id();
    IF scoped_instance IS NULL OR scoped_instance<>p_instance_id THEN
        RAISE EXCEPTION 'POLL_LEASE_SCOPE_DENIED';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(p_instance_id, 0));
    SELECT state INTO prior_state FROM editorial_control.source_poll_leases
      WHERE instance_id=p_instance_id AND poll_id=p_poll_id FOR UPDATE;
    IF FOUND THEN RETURN 'lease_unknown'; END IF;
    SELECT * INTO admission FROM editorial_control.poll_admission_assertions a
      WHERE a.assertion_id=p_assertion_id AND a.instance_id=p_instance_id FOR UPDATE;
    IF NOT FOUND OR admission.poll_id<>p_poll_id OR admission.source_id<>p_source_id
       OR admission.operation<>'new_collection' OR admission.profile<>'news'
       OR admission.activation_revision<>p_activation_revision
       OR admission.profile_revision<>p_profile_revision OR admission.consumed_at IS NOT NULL
       OR admission.expires_at<=clock_timestamp() THEN
        RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_INVALID';
    END IF;
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_pause_requests
               WHERE instance_id=p_instance_id AND state='pending') THEN RETURN 'pause_pending'; END IF;
    IF NOT EXISTS (
        SELECT 1 FROM editorial_control.profile_activation_state a
        WHERE a.instance_id=p_instance_id AND a.state='polling'
          AND a.activation_revision=p_activation_revision
          AND a.profile_revision=p_profile_revision AND a.source_ids @> jsonb_build_array(p_source_id)
    ) THEN RETURN 'activation_changed'; END IF;
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases
               WHERE instance_id=p_instance_id AND source_id=p_source_id AND state='active') THEN
        RETURN 'lease_unknown';
    END IF;
    INSERT INTO editorial_control.source_poll_leases
        (instance_id,poll_id,source_id,activation_revision,profile_revision,state)
    VALUES (p_instance_id,p_poll_id,p_source_id,p_activation_revision,p_profile_revision,'active');
    INSERT INTO editorial_control.source_poll_lease_events
        (event_id,instance_id,poll_id,state,admission_receipt)
    VALUES (p_event_id,p_instance_id,p_poll_id,'active',admission.admission_receipt);
    UPDATE editorial_control.poll_admission_assertions SET consumed_at=clock_timestamp()
      WHERE assertion_id=p_assertion_id AND consumed_at IS NULL;
    IF NOT FOUND THEN RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_CONSUME_CONFLICT'; END IF;
    RETURN 'leased';
END;
$$;
REVOKE ALL ON FUNCTION editorial_control.issue_source_poll_admission_assertion(
    uuid,uuid,text,bigint,text,jsonb,uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION editorial_control.create_source_poll_lease(
    uuid,text,uuid,text,bigint,text,uuid) FROM PUBLIC;
"""


def _replace_contract_fragments(source: str, replacements: tuple[tuple[str, str], ...]) -> str:
    for old, new in replacements:
        source = _replace_contract_fragment(source, old, new)
    return source


POLL_ADMISSION_ASSERTION_DDL_V8 = _replace_contract_fragments(
    POLL_ADMISSION_ASSERTION_DDL,
    (
        (
            "    new_id uuid;\n",
            "    new_id uuid;\n    receipt_keys integer;\n",
        ),
        (
            "    IF scoped_instance IS NULL THEN RAISE EXCEPTION 'POLL_ADMISSION_ISSUER_SCOPE_DENIED'; END IF;\n",
            "    IF scoped_instance IS NULL THEN RAISE EXCEPTION 'POLL_ADMISSION_ISSUER_SCOPE_DENIED'; END IF;\n"
            "    IF p_admission_receipt IS NULL OR jsonb_typeof(p_admission_receipt) IS DISTINCT FROM 'object' THEN\n"
            "        RAISE EXCEPTION 'POLL_ADMISSION_ASSERTION_INVALID';\n"
            "    END IF;\n"
            "    SELECT count(*) INTO receipt_keys FROM jsonb_object_keys(p_admission_receipt);\n",
        ),
        (
            "       OR p_admission_receipt IS NULL OR jsonb_typeof(p_admission_receipt) IS DISTINCT FROM 'object'\n"
            "       OR jsonb_object_length(p_admission_receipt) NOT IN (10,11)\n",
            "       OR receipt_keys NOT IN (10,11)\n",
        ),
        (
            "OR ((p_admission_receipt ? 'ready_sha256') <> (jsonb_object_length(p_admission_receipt)=11))",
            "OR ((p_admission_receipt ? 'ready_sha256') <> (receipt_keys=11))",
        ),
        (
            "UPDATE editorial_control.poll_admission_assertions SET expired_at=clock_timestamp()\n"
            "                  WHERE assertion_id=prior.assertion_id AND expired_at IS NULL AND consumed_at IS NULL;",
            "UPDATE editorial_control.poll_admission_assertions AS assertion\n"
            "                  SET expired_at=clock_timestamp()\n"
            "                  WHERE assertion.assertion_id=prior.assertion_id\n"
            "                    AND assertion.expired_at IS NULL AND assertion.consumed_at IS NULL;",
        ),
        (
            "p_admission_receipt->>'reason_code' IS DISTINCT FROM CASE\n"
            "            WHEN p_admission_receipt->>'state'='allowed' THEN 'STORAGE_ADMISSION_ALLOWED'\n"
            "            ELSE 'STORAGE_ADMISSION_WARNING' END THEN",
            "p_admission_receipt->>'reason_code' IS DISTINCT FROM (CASE\n"
            "            WHEN p_admission_receipt->>'state'='allowed' THEN 'STORAGE_ADMISSION_ALLOWED'\n"
            "            ELSE 'STORAGE_ADMISSION_WARNING' END) THEN",
        ),
    ),
)

_ISSUE_ASSERTION_SIGNATURE = (
    "editorial_control.issue_source_poll_admission_assertion(uuid,uuid,text,bigint,text,jsonb,uuid)"
)
_ISSUE_ASSERTION_HEADER = (
    "CREATE OR REPLACE FUNCTION editorial_control.issue_source_poll_admission_assertion("
)
_ISSUE_ASSERTION_SQL_V8 = (
    _ISSUE_ASSERTION_HEADER
    + POLL_ADMISSION_ASSERTION_DDL_V8.split(_ISSUE_ASSERTION_HEADER, 1)[1].split("\n$$;", 1)[0]
    + "\n$$;"
)
_ISSUE_ASSERTION_SQL_V9 = _replace_contract_fragments(
    _ISSUE_ASSERTION_SQL_V8,
    (
        ("    new_id uuid;\n", "    new_id uuid;\n    orphan_cutoff timestamptz;\n"),
        (
            "    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases l\n"
            "               WHERE l.instance_id=scoped_instance AND l.source_id=p_source_id AND l.state='active')\n",
            """    orphan_cutoff := clock_timestamp();
    -- A previous activation can no longer consume its expired assertion.
    -- Preserve every assertion for audit and preserve any exact lease state.
    UPDATE editorial_control.poll_admission_assertions AS assertion
       SET expired_at=orphan_cutoff
     WHERE assertion.instance_id=scoped_instance AND assertion.source_id=p_source_id
       AND assertion.activation_revision<p_activation_revision
       AND assertion.consumed_at IS NULL AND assertion.expired_at IS NULL
       AND assertion.expires_at<=orphan_cutoff
       AND NOT EXISTS (SELECT 1 FROM editorial_control.source_poll_leases AS lease
                       WHERE lease.instance_id=assertion.instance_id AND lease.poll_id=assertion.poll_id)
       AND EXISTS (SELECT 1 FROM editorial_control.profile_activation_state AS activation
                   WHERE activation.instance_id=scoped_instance AND activation.state='polling'
                     AND activation.activation_revision=p_activation_revision
                     AND activation.profile_revision=p_profile_revision
                     AND activation.source_ids @> jsonb_build_array(p_source_id));
    IF EXISTS (SELECT 1 FROM editorial_control.source_poll_leases l
               WHERE l.instance_id=scoped_instance AND l.source_id=p_source_id AND l.state='active')
""",
        ),
    ),
)
POLL_ADMISSION_ASSERTION_DDL_V9 = _replace_contract_fragment(
    POLL_ADMISSION_ASSERTION_DDL_V8, _ISSUE_ASSERTION_SQL_V8, _ISSUE_ASSERTION_SQL_V9,
)

class RegistryError(ValueError):
    """A rejected registry command with a stable machine-readable code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def validate_database_conninfo(
    dsn: str, *, expected_db: str, expected_host: str, expected_user: str,
) -> dict[str, str]:
    """Validate a libpq DSN without accepting service, hostaddr, or routing overrides."""
    from psycopg.conninfo import conninfo_to_dict

    parsed = conninfo_to_dict(dsn)
    if set(parsed) - SAFE_DATABASE_DSN_KEYS:
        raise RegistryError("DATABASE_DSN_OPTION_UNSUPPORTED")
    if parsed.get("dbname") != expected_db:
        raise RegistryError("DATABASE_NAME_MISMATCH")
    if parsed.get("host") != expected_host:
        raise RegistryError("DATABASE_HOST_MISMATCH")
    if parsed.get("user") != expected_user:
        raise RegistryError("DATABASE_USER_MISMATCH")
    if parsed.get("port", "5432") != "5432":
        raise RegistryError("DATABASE_PORT_MISMATCH")
    return parsed


def validate_disposable_test_database(dsn: str, *, disposable_marker: str) -> dict[str, str]:
    """Require an explicit disposable marker and a test-only database name before destructive checks."""
    if disposable_marker != "1":
        raise RegistryError("TEST_DATABASE_DISPOSABLE_MARKER_REQUIRED")
    from psycopg.conninfo import conninfo_to_dict

    parsed = conninfo_to_dict(dsn)
    if set(parsed) - SAFE_DATABASE_DSN_KEYS:
        raise RegistryError("TEST_DATABASE_DSN_OPTION_UNSUPPORTED")
    dbname = parsed.get("dbname", "")
    if not dbname.endswith(("_test", "_fixture")):
        raise RegistryError("TEST_DATABASE_NAME_NOT_DISPOSABLE")
    return parsed


def canonical_config(config: dict[str, Any]) -> tuple[bytes, str]:
    """Validate a profile and return its canonical UTF-8 bytes and content revision."""
    validate_profile(config)
    raw = json.dumps(config, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    return raw, "sha256:" + hashlib.sha256(raw).hexdigest()


def initialize(connection) -> None:
    """Initialize or verify the pinned control schema; never upgrade implicitly."""
    ddl_digest = _schema_v9_digest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute("SELECT version, ddl_sha256 FROM editorial_control.schema_meta WHERE singleton=true")
            existing = cursor.fetchone()
            if existing and existing != (SCHEMA_VERSION, ddl_digest):
                raise RegistryError("SCHEMA_MIGRATION_REQUIRED")
            if existing is None:
                cursor.execute("SELECT to_regclass('editorial_control.instances')")
                if cursor.fetchone()[0] is not None:
                    raise RegistryError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(DDL)
            cursor.execute(INSTANCE_RLS_DDL)
            cursor.execute(POLL_LEASE_DDL)
            cursor.execute(POLL_LEASE_RLS_DDL)
            cursor.execute(POLL_METRICS_ROLE_DDL)
            cursor.execute(POLL_ADMISSION_RECEIPT_DDL_V8)
            cursor.execute(POLL_ADMISSION_ASSERTION_DDL_V9)
            if existing is None:
                cursor.execute("INSERT INTO editorial_control.schema_meta(singleton, version, ddl_sha256) "
                               "VALUES (true, %s, %s)", (SCHEMA_VERSION, ddl_digest))


def migrate_v1_to_v2(connection) -> None:
    """Explicitly add the activation journal to a verified v1 control schema."""
    ddl_digest = SCHEMA_V2_DDL_SHA256
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute("SELECT version, ddl_sha256 FROM editorial_control.schema_meta WHERE singleton=true FOR UPDATE")
            existing = cursor.fetchone()
            if existing == (2, ddl_digest):
                return
            if existing != (1, SCHEMA_V1_DDL_SHA256):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.instances')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(DDL)
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=2, ddl_sha256=%s "
                "WHERE singleton=true AND version=1 AND ddl_sha256=%s",
                (ddl_digest, SCHEMA_V1_DDL_SHA256),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def migrate_v2_to_v3(connection) -> None:
    """Add database-enforced instance row isolation to the verified v2 registry."""
    ddl_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL).encode("utf-8")
    ).hexdigest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                "WHERE singleton=true FOR UPDATE"
            )
            existing = cursor.fetchone()
            if existing == (3, ddl_digest):
                return
            if existing != (2, SCHEMA_V2_DDL_SHA256):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.instances')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(INSTANCE_RLS_DDL)
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=3, ddl_sha256=%s "
                "WHERE singleton=true AND version=2 AND ddl_sha256=%s",
                (ddl_digest, SCHEMA_V2_DDL_SHA256),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def migrate_v3_to_v4(connection) -> None:
    """Add durable poll leases and pause requests to the verified v3 registry."""
    ddl_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL).encode("utf-8")
    ).hexdigest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                "WHERE singleton=true FOR UPDATE"
            )
            existing = cursor.fetchone()
            if existing == (4, ddl_digest):
                return
            if existing != (3, SCHEMA_V3_DDL_SHA256):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.instances')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(POLL_LEASE_DDL)
            cursor.execute(POLL_LEASE_RLS_DDL)
            from psycopg import sql

            cursor.execute("SELECT role_name FROM editorial_control.api_role_instances")
            for (role_name,) in cursor.fetchall():
                identifier = sql.Identifier(role_name)
                for table in ("source_poll_leases", "source_poll_lease_events",
                              "source_poll_pause_requests", "source_poll_pause_events"):
                    cursor.execute(sql.SQL(
                        "GRANT SELECT ON editorial_control.{} TO {}"
                    ).format(sql.Identifier(table), identifier))
                for signature in (
                    "request_source_poll_pause(uuid,uuid,text,text,bigint,text)",
                    "complete_source_poll_pause(uuid,uuid,text,bigint)",
                ):
                    cursor.execute(sql.SQL(
                        "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                    ).format(sql.SQL(signature), identifier))
            cursor.execute("SELECT role_name FROM editorial_control.poll_role_instances")
            for (role_name,) in cursor.fetchall():
                identifier = sql.Identifier(role_name)
                for table in ("instances", "profile_revisions", "profile_activation_state",
                              "profile_activation_events", "source_poll_leases",
                              "source_poll_lease_events", "source_poll_pause_requests",
                              "source_poll_pause_events"):
                    cursor.execute(sql.SQL("GRANT SELECT ON editorial_control.{} TO {}").format(
                        sql.Identifier(table), identifier))
                for signature in (
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text)",
                    "finish_source_poll_lease(uuid,text,uuid,text)",
                ):
                    cursor.execute(sql.SQL(
                        "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                    ).format(sql.SQL(signature), identifier))
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=4, ddl_sha256=%s "
                "WHERE singleton=true AND version=3 AND ddl_sha256=%s",
                (ddl_digest, SCHEMA_V3_DDL_SHA256),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def migrate_v4_to_v5(connection) -> None:
    """Add an instance-bound, SELECT-only control role for metrics probes."""
    previous_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL).encode("utf-8")
    ).hexdigest()
    current_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL).encode("utf-8")
    ).hexdigest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                "WHERE singleton=true FOR UPDATE"
            )
            existing = cursor.fetchone()
            if existing == (5, current_digest):
                return
            if existing != (4, previous_digest):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.poll_role_instances')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(POLL_METRICS_ROLE_DDL)
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=5, ddl_sha256=%s "
                "WHERE singleton=true AND version=4 AND ddl_sha256=%s",
                (current_digest, previous_digest),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def migrate_v5_to_v6(connection) -> None:
    """Bind new durable poll-lease events to their storage admission receipt."""
    previous_digest = SCHEMA_V5_DDL_SHA256
    current_digest = SCHEMA_V6_DDL_SHA256
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                "WHERE singleton=true FOR UPDATE"
            )
            existing = cursor.fetchone()
            if existing == (6, current_digest):
                return
            if existing != (5, previous_digest):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.source_poll_lease_events')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(POLL_ADMISSION_RECEIPT_DDL)
            from psycopg import sql

            cursor.execute("SELECT role_name FROM editorial_control.poll_role_instances")
            for (role_name,) in cursor.fetchall():
                identifier = sql.Identifier(role_name)
                cursor.execute(sql.SQL(
                    "REVOKE ALL ON FUNCTION editorial_control.{} FROM {}"
                ).format(sql.SQL("create_source_poll_lease(uuid,text,uuid,text,bigint,text)"), identifier))
                cursor.execute(sql.SQL(
                    "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                ).format(sql.SQL(
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)"
                ), identifier))
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=6, ddl_sha256=%s "
                "WHERE singleton=true AND version=5 AND ddl_sha256=%s",
                (current_digest, previous_digest),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def migrate_v6_to_v7(connection) -> None:
    """Move poll admission from worker-supplied JSON to issuer assertions."""
    previous_digest = SCHEMA_V6_DDL_SHA256
    current_digest = SCHEMA_V7_DDL_SHA256
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                "WHERE singleton=true FOR UPDATE"
            )
            existing = cursor.fetchone()
            if existing == (7, current_digest):
                return
            if existing != (6, previous_digest):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.source_poll_lease_events')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(POLL_ADMISSION_ASSERTION_DDL)
            from psycopg import sql

            cursor.execute("SELECT role_name FROM editorial_control.poll_role_instances")
            for (role_name,) in cursor.fetchall():
                identifier = sql.Identifier(role_name)
                for signature in (
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text)",
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)",
                ):
                    cursor.execute(sql.SQL(
                        "REVOKE ALL ON FUNCTION editorial_control.{} FROM {}"
                    ).format(sql.SQL(signature), identifier))
                cursor.execute(sql.SQL(
                    "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                ).format(sql.SQL(
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)"
                ), identifier))
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=7, ddl_sha256=%s "
                "WHERE singleton=true AND version=6 AND ddl_sha256=%s",
                (current_digest, previous_digest),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def _schema_digest(assertion_ddl: str) -> str:
    return hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL + "\n" + POLL_ADMISSION_RECEIPT_DDL_V8 + "\n"
         + assertion_ddl).encode("utf-8")
    ).hexdigest()


def _schema_v8_digest() -> str:
    return _schema_digest(POLL_ADMISSION_ASSERTION_DDL_V8)


def _schema_v9_digest() -> str:
    return _schema_digest(POLL_ADMISSION_ASSERTION_DDL_V9)


def _validate_function_execute_scope(cursor, signature: str, expected_roles: set[str]) -> None:
    cursor.execute(
        "SELECT p.oid, pg_get_userbyid(p.proowner) FROM pg_proc p "
        "WHERE p.oid=to_regprocedure(%s)", (signature,),
    )
    function = cursor.fetchone()
    if function is None:
        raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
    function_oid, owner = function
    cursor.execute(
        "SELECT x.grantee, r.rolname, x.privilege_type FROM pg_proc p "
        "CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS x "
        "LEFT JOIN pg_roles r ON r.oid=x.grantee "
        "WHERE p.oid=%s",
        (function_oid,),
    )
    for grantee_oid, grantee, privilege in cursor.fetchall():
        if privilege != "EXECUTE":
            raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
        if grantee_oid == 0 or grantee not in expected_roles | {owner}:
            raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
    cursor.execute(
        "SELECT rolname FROM pg_roles WHERE NOT rolsuper "
        "AND has_function_privilege(oid, %s, 'EXECUTE')",
        (function_oid,),
    )
    effective_roles = {row[0] for row in cursor.fetchall()}
    if effective_roles - expected_roles - {owner}:
        raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
    if not expected_roles.issubset(effective_roles):
        raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def _validate_v8_function_execute_scopes(cursor, poll_roles: set[str], issuer_roles: set[str]) -> None:
    _validate_function_execute_scope(
        cursor, "editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)",
        poll_roles,
    )
    _validate_function_execute_scope(
        cursor, _ISSUE_ASSERTION_SIGNATURE,
        issuer_roles,
    )
    for legacy_signature in (
        "editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text)",
        "editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)",
    ):
        _validate_function_execute_scope(cursor, legacy_signature, set())


def _poll_function_roles(cursor) -> tuple[set[str], set[str]]:
    cursor.execute("SELECT role_name FROM editorial_control.poll_role_instances")
    poll_roles = {role_name for (role_name,) in cursor.fetchall()}
    cursor.execute(
        "SELECT role_name FROM editorial_control.poll_admission_issuer_role_instances"
    )
    issuer_roles = {role_name for (role_name,) in cursor.fetchall()}
    return poll_roles, issuer_roles


def _migrate_registry_to_v8(connection, *, expected_version: int, expected_digest: str) -> None:
    """Apply corrected admission functions directly to a pinned v5/v6/v7 schema."""
    from psycopg import sql

    current_digest = _schema_v8_digest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('editorial_control.schema_meta')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                "WHERE singleton=true FOR UPDATE"
            )
            existing = cursor.fetchone()
            if existing == (8, current_digest):
                poll_roles, issuer_roles = _poll_function_roles(cursor)
                _validate_v8_function_execute_scopes(cursor, poll_roles, issuer_roles)
                return
            if existing != (expected_version, expected_digest):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            for relation in (
                "editorial_control.instances",
                "editorial_control.source_poll_lease_events",
                "editorial_control.poll_role_instances",
            ):
                cursor.execute("SELECT to_regclass(%s)", (relation,))
                if cursor.fetchone()[0] is None:
                    raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(POLL_ADMISSION_RECEIPT_DDL_V8)
            cursor.execute(POLL_ADMISSION_ASSERTION_DDL_V8)
            cursor.execute("SELECT role_name FROM editorial_control.poll_role_instances")
            poll_roles = {role_name for (role_name,) in cursor.fetchall()}
            for role_name in sorted(poll_roles):
                identifier = sql.Identifier(role_name)
                for signature in (
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text)",
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)",
                ):
                    cursor.execute(sql.SQL(
                        "REVOKE ALL ON FUNCTION editorial_control.{} FROM {}"
                    ).format(sql.SQL(signature), identifier))
                cursor.execute(sql.SQL(
                    "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                ).format(sql.SQL(
                    "create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)"
                ), identifier))
            cursor.execute(
                "SELECT role_name FROM editorial_control.poll_admission_issuer_role_instances"
            )
            issuer_roles = {role_name for (role_name,) in cursor.fetchall()}
            for role_name in sorted(issuer_roles):
                cursor.execute(sql.SQL(
                    "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                ).format(sql.SQL(
                    "issue_source_poll_admission_assertion(uuid,uuid,text,bigint,text,jsonb,uuid)"
                ), sql.Identifier(role_name)))
            _validate_v8_function_execute_scopes(cursor, poll_roles, issuer_roles)
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=8, ddl_sha256=%s "
                "WHERE singleton=true AND version=%s AND ddl_sha256=%s",
                (current_digest, expected_version, expected_digest),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def migrate_v5_to_v8(connection) -> None:
    """Upgrade a verified v5 registry directly, avoiding PostgreSQL-incompatible v6/v7 DDL."""
    _migrate_registry_to_v8(
        connection, expected_version=5, expected_digest=SCHEMA_V5_DDL_SHA256,
    )


def migrate_v6_to_v8(connection) -> None:
    """Upgrade a verified v6 registry while preserving its historical rows and roles."""
    _migrate_registry_to_v8(
        connection, expected_version=6, expected_digest=SCHEMA_V6_DDL_SHA256,
    )


def migrate_v7_to_v8(connection) -> None:
    """Upgrade a verified v7 registry while preserving its assertions and role grants."""
    _migrate_registry_to_v8(
        connection, expected_version=7, expected_digest=SCHEMA_V7_DDL_SHA256,
    )


def migrate_v8_to_v9(connection) -> None:
    """Patch only the pinned issuer function and retain the original ACL."""
    previous_digest, current_digest = _schema_v8_digest(), _schema_v9_digest()
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
        cursor.execute("SELECT to_regclass('editorial_control.schema_meta')")
        if cursor.fetchone()[0] is None:
            raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
        cursor.execute("SELECT version, ddl_sha256 FROM editorial_control.schema_meta "
                       "WHERE singleton=true FOR UPDATE")
        current = cursor.fetchone()
        if current not in {(8, previous_digest), (9, current_digest)}:
            raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
        expected_sql = _ISSUE_ASSERTION_SQL_V8 if current[0] == 8 else _ISSUE_ASSERTION_SQL_V9
        cursor.execute(
            "SELECT prosrc,prosecdef,proconfig FROM pg_proc WHERE oid=to_regprocedure(%s)",
            (_ISSUE_ASSERTION_SIGNATURE,),
        )
        expected_body = expected_sql.split("$$", 2)[1]
        if cursor.fetchone() != (expected_body, True, ["search_path=pg_catalog, editorial_control"]):
            raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
        poll_roles, issuer_roles = _poll_function_roles(cursor)
        _validate_v8_function_execute_scopes(cursor, poll_roles, issuer_roles)
        if current[0] == 9:
            return
        cursor.execute(_ISSUE_ASSERTION_SQL_V9)
        _validate_v8_function_execute_scopes(cursor, poll_roles, issuer_roles)
        cursor.execute(
            "UPDATE editorial_control.schema_meta SET version=9,ddl_sha256=%s "
            "WHERE singleton=true AND version=8 AND ddl_sha256=%s",
            (current_digest, previous_digest),
        )
        if cursor.rowcount != 1:
            raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def api_role_name(instance_id: str) -> str:
    """Return the deterministic least-privilege DB login for one profile instance."""
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise RegistryError("INSTANCE_ID_INVALID")
    return "api_" + instance_id.replace("-", "_")


def provision_instance_api_role(connection, *, instance_id: str, password: str) -> str:
    """Create/rotate one nonprivileged, RLS-scoped database login for an instance."""
    from psycopg import sql

    role_name = api_role_name(instance_id)
    if not isinstance(password, str) or len(password) < 32 or "\n" in password or "\r" in password:
        raise RegistryError("API_ROLE_PASSWORD_INVALID")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT role_name FROM editorial_control.api_role_instances WHERE instance_id=%s",
                (instance_id,),
            )
            mapped = cursor.fetchone()
            if mapped is not None and mapped[0] != role_name:
                raise RegistryError("API_ROLE_MAPPING_CONFLICT")
            cursor.execute(
                "SELECT instance_id FROM editorial_control.api_role_instances WHERE role_name=%s",
                (role_name,),
            )
            mapped_instance = cursor.fetchone()
            if mapped_instance is not None and mapped_instance[0] != instance_id:
                raise RegistryError("API_ROLE_MAPPING_CONFLICT")
            cursor.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
                "FROM pg_roles WHERE rolname=%s", (role_name,),
            )
            existing_role = cursor.fetchone()
            if existing_role:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_shdepend "
                    "WHERE refclassid='pg_authid'::regclass "
                    "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) "
                    "AND deptype='o')", (role_name,),
                )
                if cursor.fetchone()[0]:
                    raise RegistryError("API_ROLE_OWNS_DATABASE_OBJECT")
            statement = "ALTER ROLE" if existing_role else "CREATE ROLE"
            cursor.execute(sql.SQL(
                "{} {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS"
            ).format(sql.SQL(statement), sql.Identifier(role_name), sql.Literal(password)))
            cursor.execute(
                "SELECT granted.rolname, member.rolname FROM pg_auth_members membership "
                "JOIN pg_roles granted ON granted.oid=membership.roleid "
                "JOIN pg_roles member ON member.oid=membership.member "
                "WHERE member.rolname=%s OR granted.rolname=%s", (role_name, role_name),
            )
            for granted_role, member_role in cursor.fetchall():
                if member_role == role_name:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(granted_role), sql.Identifier(role_name),
                    ))
                else:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(role_name), sql.Identifier(member_role),
                    ))
            # A deterministic login can predate this provisioning call and may
            # carry grants outside the allowlist. RLS does not constrain
            # TRUNCATE. Ownership was rejected above, so DROP OWNED safely clears
            # stale object, schema, database, and default privileges before the
            # allowlist is restored. RESTRICT remains the default.
            cursor.execute("SELECT current_database()")
            database_name = cursor.fetchone()[0]
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}")
                           .format(sql.Identifier(database_name), sql.Identifier(role_name)))
            cursor.execute(
                "INSERT INTO editorial_control.api_role_instances(role_name, instance_id) "
                "VALUES (%s, %s) ON CONFLICT (role_name) DO UPDATE "
                "SET instance_id=EXCLUDED.instance_id WHERE "
                "editorial_control.api_role_instances.instance_id=EXCLUDED.instance_id",
                (role_name, instance_id),
            )
            if cursor.rowcount != 1:
                raise RegistryError("API_ROLE_MAPPING_CONFLICT")
            cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_control TO {}")
                           .format(sql.Identifier(role_name)))
            table_privileges = {
                "instances": "SELECT, INSERT, UPDATE",
                "profile_revisions": "SELECT, INSERT",
                "commands": "SELECT, INSERT",
                "target_bindings": "SELECT, INSERT",
                "target_binding_commands": "SELECT, INSERT",
                "profile_activation_state": "SELECT, INSERT, UPDATE",
                "profile_activation_events": "SELECT, INSERT",
                "source_poll_leases": "SELECT",
                "source_poll_lease_events": "SELECT",
                "source_poll_pause_requests": "SELECT",
                "source_poll_pause_events": "SELECT",
            }
            for table, privileges in table_privileges.items():
                cursor.execute(sql.SQL("GRANT {} ON editorial_control.{} TO {}")
                               .format(sql.SQL(privileges), sql.Identifier(table),
                                       sql.Identifier(role_name)))
            for signature in (
                "request_source_poll_pause(uuid,uuid,text,text,bigint,text)",
                "complete_source_poll_pause(uuid,uuid,text,bigint)",
            ):
                cursor.execute(sql.SQL(
                    "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
                ).format(sql.SQL(signature), sql.Identifier(role_name)))
    return role_name


def poll_worker_role_name(instance_id: str) -> str:
    """Return the deterministic database login for one isolated NEWS poll worker."""
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise RegistryError("INSTANCE_ID_INVALID")
    return "poll_" + instance_id.replace("-", "_")


def poll_admission_issuer_role_name(instance_id: str) -> str:
    """Return the separate per-instance database login for admission issuance."""
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise RegistryError("INSTANCE_ID_INVALID")
    return "admit_" + instance_id.replace("-", "_")


def metrics_role_name(instance_id: str) -> str:
    """Return the deterministic SELECT-only control metrics login for an instance."""
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise RegistryError("INSTANCE_ID_INVALID")
    return "metrics_" + instance_id.replace("-", "_")


def provision_instance_metrics_role(
    connection, *, instance_id: str, password: str, require_new: bool = False,
    creation_marker: str | None = None,
) -> str:
    """Provision an isolated control-plane SELECT-only login for one metrics reader."""
    from psycopg import sql

    role_name = metrics_role_name(instance_id)
    if not isinstance(password, str) or len(password) < 32 or "\n" in password or "\r" in password:
        raise RegistryError("METRICS_ROLE_PASSWORD_INVALID")
    if creation_marker is not None and (
        not require_new or not re.fullmatch(r"metrics-role-test:[0-9a-f]{32}", creation_marker)
    ):
        raise RegistryError("METRICS_ROLE_CREATION_MARKER_INVALID")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT instance_id FROM editorial_control.api_role_instances WHERE role_name=%s "
                "UNION ALL SELECT instance_id FROM editorial_control.poll_role_instances WHERE role_name=%s",
                (role_name, role_name),
            )
            if cursor.fetchone() is not None:
                raise RegistryError("METRICS_ROLE_MAPPING_CONFLICT")
            cursor.execute(
                "SELECT instance_id FROM editorial_control.metrics_role_instances WHERE role_name=%s",
                (role_name,),
            )
            mapped = cursor.fetchone()
            if mapped is not None and mapped[0] != instance_id:
                raise RegistryError("METRICS_ROLE_MAPPING_CONFLICT")
            cursor.execute(
                "SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls "
                "FROM pg_roles WHERE rolname=%s", (role_name,),
            )
            existing = cursor.fetchone()
            if existing is not None and require_new:
                raise RegistryError("METRICS_ROLE_ALREADY_EXISTS")
            if existing:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_shdepend "
                    "WHERE refclassid='pg_authid'::regclass "
                    "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) AND deptype='o')",
                    (role_name,),
                )
                if cursor.fetchone()[0]:
                    raise RegistryError("METRICS_ROLE_OWNS_DATABASE_OBJECT")
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_shdepend "
                    "WHERE refclassid='pg_authid'::regclass "
                    "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) "
                    "AND dbid<>0 AND dbid<>(SELECT oid FROM pg_database "
                    "WHERE datname=current_database()))", (role_name,),
                )
                if cursor.fetchone()[0]:
                    raise RegistryError("METRICS_ROLE_CROSS_DATABASE_PRIVILEGES")
            statement = "ALTER ROLE" if existing else "CREATE ROLE"
            cursor.execute(sql.SQL(
                "{} {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS"
            ).format(sql.SQL(statement), sql.Identifier(role_name), sql.Literal(password)))
            if creation_marker is not None:
                cursor.execute(sql.SQL("COMMENT ON ROLE {} IS {}").format(
                    sql.Identifier(role_name), sql.Literal(creation_marker)))
            cursor.execute(
                "SELECT granted.rolname,member.rolname FROM pg_auth_members m "
                "JOIN pg_roles granted ON granted.oid=m.roleid "
                "JOIN pg_roles member ON member.oid=m.member "
                "WHERE member.rolname=%s OR granted.rolname=%s", (role_name, role_name),
            )
            for granted, member in cursor.fetchall():
                if member == role_name:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(granted), sql.Identifier(role_name)))
                else:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(role_name), sql.Identifier(member)))
            cursor.execute("SELECT current_database()")
            database_name = cursor.fetchone()[0]
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database_name), sql.Identifier(role_name)))
            cursor.execute(
                "INSERT INTO editorial_control.metrics_role_instances(role_name,instance_id) "
                "VALUES (%s,%s) ON CONFLICT(role_name) DO UPDATE "
                "SET instance_id=EXCLUDED.instance_id WHERE "
                "editorial_control.metrics_role_instances.instance_id=EXCLUDED.instance_id",
                (role_name, instance_id),
            )
            if cursor.rowcount != 1:
                raise RegistryError("METRICS_ROLE_MAPPING_CONFLICT")
            cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_control TO {}").format(
                sql.Identifier(role_name)))
            for table in ("instances", "profile_revisions", "profile_activation_state",
                          "source_poll_leases", "source_poll_pause_requests"):
                cursor.execute(sql.SQL("GRANT SELECT ON editorial_control.{} TO {}").format(
                    sql.Identifier(table), sql.Identifier(role_name)))
            cursor.execute(
                "SELECT has_schema_privilege(%s,'editorial_control','CREATE'), "
                "has_database_privilege(%s,current_database(),'CREATE')",
                (role_name, role_name),
            )
            if cursor.fetchone() != (False, False):
                raise RegistryError("METRICS_ROLE_CREATE_PRIVILEGE_INVALID")
    return role_name


def provision_instance_poll_worker_role(connection, *, instance_id: str, password: str) -> str:
    """Create a profile-scoped read/lease-only login for the NEWS poll process."""
    from psycopg import sql

    role_name = poll_worker_role_name(instance_id)
    if not isinstance(password, str) or len(password) < 32 or "\n" in password or "\r" in password:
        raise RegistryError("POLL_WORKER_ROLE_PASSWORD_INVALID")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT instance_id FROM editorial_control.poll_role_instances WHERE role_name=%s",
                           (role_name,))
            mapping = cursor.fetchone()
            if mapping is not None and mapping[0] != instance_id:
                raise RegistryError("POLL_WORKER_ROLE_MAPPING_CONFLICT")
            cursor.execute(
                "SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls "
                "FROM pg_roles WHERE rolname=%s", (role_name,),
            )
            existing = cursor.fetchone()
            if existing:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_shdepend WHERE refclassid='pg_authid'::regclass "
                    "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) AND deptype='o')",
                    (role_name,),
                )
                if cursor.fetchone()[0]:
                    raise RegistryError("POLL_WORKER_ROLE_OWNS_DATABASE_OBJECT")
            statement = "ALTER ROLE" if existing else "CREATE ROLE"
            cursor.execute(sql.SQL(
                "{} {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS"
            ).format(sql.SQL(statement), sql.Identifier(role_name), sql.Literal(password)))
            cursor.execute(
                "SELECT granted.rolname,member.rolname FROM pg_auth_members m "
                "JOIN pg_roles granted ON granted.oid=m.roleid "
                "JOIN pg_roles member ON member.oid=m.member "
                "WHERE member.rolname=%s OR granted.rolname=%s", (role_name, role_name),
            )
            for granted, member in cursor.fetchall():
                if member == role_name:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(granted), sql.Identifier(role_name)))
                else:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(role_name), sql.Identifier(member)))
            cursor.execute("SELECT current_database()")
            database_name = cursor.fetchone()[0]
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database_name), sql.Identifier(role_name)))
            cursor.execute(
                "INSERT INTO editorial_control.poll_role_instances(role_name,instance_id) "
                "VALUES (%s,%s) ON CONFLICT(role_name) DO UPDATE SET instance_id=EXCLUDED.instance_id "
                "WHERE editorial_control.poll_role_instances.instance_id=EXCLUDED.instance_id",
                (role_name, instance_id),
            )
            if cursor.rowcount != 1:
                raise RegistryError("POLL_WORKER_ROLE_MAPPING_CONFLICT")
            cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_control TO {}").format(
                sql.Identifier(role_name)))
            for signature in (
                "create_source_poll_lease(uuid,text,uuid,text,bigint,text)",
                "create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)",
            ):
                cursor.execute(sql.SQL(
                    "REVOKE ALL ON FUNCTION editorial_control.{} FROM {}"
                ).format(sql.SQL(signature), sql.Identifier(role_name)))
            for table in ("instances", "profile_revisions", "profile_activation_state",
                          "profile_activation_events", "source_poll_leases", "source_poll_lease_events",
                          "source_poll_pause_requests", "source_poll_pause_events"):
                cursor.execute(sql.SQL("GRANT SELECT ON editorial_control.{} TO {}").format(
                    sql.Identifier(table), sql.Identifier(role_name)))
            for signature in (
                "create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)",
                "finish_source_poll_lease(uuid,text,uuid,text)",
            ):
                cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}").format(
                    sql.SQL(signature), sql.Identifier(role_name)))
    return role_name


def provision_instance_poll_admission_issuer_role(connection, *, instance_id: str,
                                                   password: str) -> str:
    """Provision an issuer-only login with no table privileges or worker membership."""
    from psycopg import sql

    role_name = poll_admission_issuer_role_name(instance_id)
    if not isinstance(password, str) or len(password) < 32 or "\n" in password or "\r" in password:
        raise RegistryError("POLL_ADMISSION_ISSUER_ROLE_PASSWORD_INVALID")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT role_name FROM editorial_control.poll_admission_issuer_role_instances "
                "WHERE instance_id=%s", (instance_id,),
            )
            mapped = cursor.fetchone()
            if mapped is not None and mapped[0] != role_name:
                raise RegistryError("POLL_ADMISSION_ISSUER_ROLE_MAPPING_CONFLICT")
            cursor.execute("SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls "
                           "FROM pg_roles WHERE rolname=%s", (role_name,))
            existing = cursor.fetchone()
            if existing:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_shdepend WHERE refclassid='pg_authid'::regclass "
                    "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) AND deptype='o')",
                    (role_name,),
                )
                if cursor.fetchone()[0]:
                    raise RegistryError("POLL_ADMISSION_ISSUER_ROLE_OWNS_OBJECT")
            command = "ALTER ROLE" if existing else "CREATE ROLE"
            cursor.execute(sql.SQL(
                "{} {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS"
            ).format(sql.SQL(command), sql.Identifier(role_name), sql.Literal(password)))
            cursor.execute(
                "SELECT granted.rolname,member.rolname FROM pg_auth_members m "
                "JOIN pg_roles granted ON granted.oid=m.roleid "
                "JOIN pg_roles member ON member.oid=m.member "
                "WHERE member.rolname=%s OR granted.rolname=%s", (role_name, role_name),
            )
            for granted, member in cursor.fetchall():
                if member == role_name:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(granted), sql.Identifier(role_name)))
                else:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(role_name), sql.Identifier(member)))
            cursor.execute("SELECT current_database()")
            database_name = cursor.fetchone()[0]
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database_name), sql.Identifier(role_name)))
            cursor.execute(
                "INSERT INTO editorial_control.poll_admission_issuer_role_instances(role_name,instance_id) "
                "VALUES (%s,%s) ON CONFLICT(role_name) DO UPDATE SET instance_id=EXCLUDED.instance_id "
                "WHERE editorial_control.poll_admission_issuer_role_instances.instance_id=EXCLUDED.instance_id",
                (role_name, instance_id),
            )
            if cursor.rowcount != 1:
                raise RegistryError("POLL_ADMISSION_ISSUER_ROLE_MAPPING_CONFLICT")
            cursor.execute(sql.SQL(
                "GRANT EXECUTE ON FUNCTION editorial_control.{} TO {}"
            ).format(sql.SQL(
                "issue_source_poll_admission_assertion(uuid,uuid,text,bigint,text,jsonb,uuid)"
            ), sql.Identifier(role_name)))
            cursor.execute(
                "SELECT has_schema_privilege(%s,'editorial_control','CREATE'), "
                "has_database_privilege(%s,current_database(),'CREATE'), "
                "has_schema_privilege(%s,'public','CREATE'), "
                "has_table_privilege(%s,'editorial_control.poll_admission_assertions','SELECT'), "
                "has_table_privilege(%s,'editorial_control.poll_admission_assertions','INSERT'), "
                "has_table_privilege(%s,'editorial_control.poll_admission_assertions','UPDATE')",
                (role_name, role_name, role_name, role_name, role_name, role_name),
            )
            if cursor.fetchone() != (False, False, False, False, False, False):
                raise RegistryError("POLL_ADMISSION_ISSUER_PRIVILEGE_INVALID")
    return role_name


def apply_profile_command(connection, *, command_id: str, actor: str,
                          config: dict[str, Any], expected_revision: str | None) -> dict[str, str]:
    """Create/update a paused config using command idempotency and revision CAS.

    Exact retries return the original result. Reusing a command ID for a
    different payload, or applying against a stale revision, is rejected.
    This function does not activate profiles or create Docker resources.
    """
    try:
        command_id = str(uuid.UUID(command_id))
    except (AttributeError, TypeError, ValueError):
        raise RegistryError("COMMAND_ID_INVALID") from None
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
        raise RegistryError("ACTOR_INVALID")
    try:
        raw, revision = canonical_config(config)
    except (TypeError, ValueError):
        raise RegistryError("PROFILE_INVALID") from None
    instance_id = config["instance_id"]

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (instance_id,))
            cursor.execute(
                "SELECT instance_id, expected_revision, resulting_revision, actor "
                "FROM editorial_control.commands WHERE command_id = %s",
                (command_id,),
            )
            prior = cursor.fetchone()
            if prior:
                if (prior[0] != instance_id or prior[1] != expected_revision
                        or prior[2] != revision or prior[3] != actor):
                    raise RegistryError("COMMAND_ID_REUSED")
                return {"instance_id": instance_id, "revision": revision, "result": "idempotent"}

            cursor.execute(
                "SELECT current_revision FROM editorial_control.instances "
                "WHERE instance_id = %s FOR UPDATE", (instance_id,),
            )
            current = cursor.fetchone()
            reuse_revision = False
            if current is None:
                if expected_revision is not None:
                    raise RegistryError("REVISION_CONFLICT")
                cursor.execute(
                    "INSERT INTO editorial_control.instances(instance_id, profile_id, current_revision) "
                    "VALUES (%s, %s, %s)", (instance_id, config["profile"], revision),
                )
                result = "created"
            else:
                if expected_revision != current[0]:
                    raise RegistryError("REVISION_CONFLICT")
                cursor.execute(
                    "SELECT state FROM editorial_control.profile_activation_state "
                    "WHERE instance_id=%s FOR UPDATE", (instance_id,),
                )
                activation = cursor.fetchone()
                if activation and activation[0] == "polling" and current[0] != revision:
                    raise RegistryError("PROFILE_POLLING_ACTIVE")
                cursor.execute("SELECT profile_id FROM editorial_control.instances WHERE instance_id=%s",
                               (instance_id,))
                if cursor.fetchone()[0] != config["profile"]:
                    raise RegistryError("PROFILE_IMMUTABLE")
                # Returning to a previous configuration changes the pointer and
                # appends a command, never the original author's history row.
                cursor.execute(
                    "SELECT config FROM editorial_control.profile_revisions "
                    "WHERE instance_id=%s AND revision=%s", (instance_id, revision),
                )
                historical = cursor.fetchone()
                if historical is not None:
                    stored = historical[0]
                    if isinstance(stored, str):
                        stored = json.loads(stored)
                    if canonical_config(stored) != (raw, revision):
                        raise RegistryError("PROFILE_REVISION_CONTENT_MISMATCH")
                    reuse_revision = True
                if current[0] == revision:
                    if not reuse_revision:
                        raise RegistryError("PROFILE_REVISION_CONTENT_MISMATCH")
                    result = "unchanged"
                    cursor.execute(
                        "INSERT INTO editorial_control.commands "
                        "(command_id, instance_id, expected_revision, resulting_revision, actor) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (command_id, instance_id, expected_revision, revision, actor),
                    )
                    return {"instance_id": instance_id, "revision": revision, "result": result}
                cursor.execute(
                    "UPDATE editorial_control.instances SET profile_id=%s, current_revision=%s, updated_at=now() "
                    "WHERE instance_id=%s", (config["profile"], revision, instance_id),
                )
                result = "updated"

            if not reuse_revision:
                cursor.execute(
                    "INSERT INTO editorial_control.profile_revisions "
                    "(instance_id, revision, config, actor, command_id) VALUES (%s, %s, %s::jsonb, %s, %s)",
                    (instance_id, revision, raw.decode("utf-8"), actor, command_id),
                )
            cursor.execute(
                "INSERT INTO editorial_control.commands "
                "(command_id, instance_id, expected_revision, resulting_revision, actor) "
                "VALUES (%s, %s, %s, %s, %s)",
                (command_id, instance_id, expected_revision, revision, actor),
            )
    return {"instance_id": instance_id, "revision": revision, "result": result}


def get_current_profile(connection, instance_id: str) -> dict[str, Any] | None:
    """Read the current immutable profile revision, or return ``None`` if absent."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.config, i.current_revision FROM editorial_control.instances i "
            "JOIN editorial_control.profile_revisions r USING(instance_id) "
            "WHERE i.instance_id=%s AND r.revision=i.current_revision", (instance_id,),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    config = row[0]
    if isinstance(config, str):
        config = json.loads(config)
    return {"config": config, "revision": row[1]}


def set_source_polling_activation(connection, *, command_id: str, actor: str,
                                  instance_id: str, expected_profile_revision: str,
                                  expected_activation_revision: int, state: str,
                                  source_ids: list[str]) -> dict[str, Any]:
    """Persist an idempotent polling-only activation with immutable history and CAS."""
    from profile_activation import compile_source_activation

    try:
        command_id = str(uuid.UUID(command_id))
    except (AttributeError, TypeError, ValueError):
        raise RegistryError("ACTIVATION_COMMAND_ID_INVALID") from None
    if (not isinstance(instance_id, str) or not instance_id.strip()
            or type(expected_activation_revision) is not int or expected_activation_revision < 0):
        raise RegistryError("ACTIVATION_REQUEST_INVALID")
    if (not isinstance(actor, str) or not actor.strip() or len(actor) > 128
            or not isinstance(expected_profile_revision, str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", expected_profile_revision)
            or not isinstance(state, str) or state not in {"paused", "polling"}
            or not isinstance(source_ids, list) or len(source_ids) > 100
            or any(not isinstance(source_id, str)
                   or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", source_id)
                   for source_id in source_ids)
            or len(set(source_ids)) != len(source_ids)
            or (state == "paused" and source_ids)
            or (state == "polling" and not source_ids)):
        raise RegistryError("ACTIVATION_REQUEST_INVALID")

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (instance_id,))
                cursor.execute(
                    "SELECT instance_id, expected_activation_revision, profile_revision, state, "
                    "plan_sha256, plan, actor, resulting_activation_revision "
                    "FROM editorial_control.profile_activation_events WHERE command_id=%s",
                    (command_id,),
                )
                prior = cursor.fetchone()
                if prior:
                    prior_plan = prior[5]
                    if isinstance(prior_plan, str):
                        prior_plan = json.loads(prior_plan)
                    requested_sources = sorted(source_ids) if isinstance(source_ids, list) else None
                    if (prior[0] != instance_id or prior[1] != expected_activation_revision
                            or prior[2] != expected_profile_revision or prior[3] != state
                            or prior[6] != str(actor).strip()
                            or [item.get("source_id") for item in prior_plan.get("sources", [])]
                            != requested_sources):
                        raise RegistryError("ACTIVATION_COMMAND_ID_REUSED")
                    if prior_plan.get("plan_sha256") != prior[4]:
                        raise RegistryError("ACTIVATION_EVENT_CORRUPT")
                    return {**prior_plan, "activation_revision": prior[7], "result": "idempotent"}
                if state == "polling":
                    cursor.execute(
                        "SELECT 1 FROM editorial_control.source_poll_pause_requests "
                        "WHERE instance_id=%s AND state='pending' LIMIT 1", (instance_id,),
                    )
                    if cursor.fetchone():
                        raise RegistryError("POLL_PAUSE_PENDING")
                cursor.execute(
                    "SELECT r.config, i.current_revision FROM editorial_control.instances i "
                    "JOIN editorial_control.profile_revisions r USING(instance_id) "
                    "WHERE i.instance_id=%s AND r.revision=i.current_revision FOR UPDATE OF i",
                    (instance_id,),
                )
                profile_row = cursor.fetchone()
                if profile_row is None:
                    raise RegistryError("INSTANCE_UNKNOWN")
                config, profile_revision = profile_row
                if isinstance(config, str):
                    config = json.loads(config)
                try:
                    plan = compile_source_activation(
                        config, profile_revision=profile_revision,
                        expected_profile_revision=expected_profile_revision,
                        command_id=command_id, actor=actor, state=state, source_ids=source_ids,
                    )
                except (TypeError, ValueError) as exc:
                    raise RegistryError(str(exc) or "ACTIVATION_REQUEST_INVALID") from None

                cursor.execute(
                    "SELECT activation_revision FROM editorial_control.profile_activation_state "
                    "WHERE instance_id=%s FOR UPDATE", (instance_id,),
                )
                current = cursor.fetchone()
                actual_revision = current[0] if current else 0
                if actual_revision != expected_activation_revision:
                    raise RegistryError("ACTIVATION_REVISION_CONFLICT")
                if state == "paused":
                    # The instance advisory lock above serializes this command with
                    # other API commands and poll leases. The API role has SELECT
                    # only; pause writes run through the scoped database functions.
                    cursor.execute(
                        "SELECT command_id,expected_profile_revision,expected_activation_revision,actor "
                        "FROM editorial_control.source_poll_pause_requests "
                        "WHERE instance_id=%s AND state='pending' ORDER BY created_at LIMIT 1",
                        (instance_id,),
                    )
                    pending = cursor.fetchone()
                    if pending and (str(pending[0]) != command_id
                                    or pending[1] != expected_profile_revision
                                    or pending[2] != expected_activation_revision
                                    or pending[3] != str(actor).strip()):
                        raise RegistryError("PAUSE_ALREADY_PENDING")
                    if not pending:
                        cursor.execute(
                            "SELECT editorial_control.request_source_poll_pause(%s,%s,%s,%s,%s,%s)",
                            (str(uuid.uuid4()), command_id, instance_id, expected_profile_revision,
                             expected_activation_revision, str(actor).strip()),
                        )
                    cursor.execute(
                        "SELECT count(*) FROM editorial_control.source_poll_leases "
                        "WHERE instance_id=%s AND state='active'", (instance_id,),
                    )
                    active_count = cursor.fetchone()[0]
                    if active_count > 0:
                        return {"instance_id": instance_id, "state": "pause_pending",
                                "pause_pending": True, "in_flight_polls": active_count,
                                "activation_revision": actual_revision, "result": "pause_pending"}
                new_revision = actual_revision + 1
                plan_json = json.dumps(plan, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":"), allow_nan=False)
                cursor.execute(
                    "INSERT INTO editorial_control.profile_activation_events "
                    "(command_id, instance_id, expected_activation_revision, "
                    "resulting_activation_revision, profile_revision, state, plan_sha256, plan, actor) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)",
                    (command_id, instance_id, actual_revision, new_revision, profile_revision,
                     state, plan["plan_sha256"], plan_json, actor.strip()),
                )
                cursor.execute(
                    "INSERT INTO editorial_control.profile_activation_state "
                    "(instance_id, activation_revision, profile_revision, state, source_ids, "
                    "plan_sha256, actor, command_id) VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s) "
                    "ON CONFLICT (instance_id) DO UPDATE SET "
                    "activation_revision=EXCLUDED.activation_revision, "
                    "profile_revision=EXCLUDED.profile_revision, state=EXCLUDED.state, "
                    "source_ids=EXCLUDED.source_ids, plan_sha256=EXCLUDED.plan_sha256, "
                    "actor=EXCLUDED.actor, command_id=EXCLUDED.command_id, updated_at=now() "
                    "WHERE editorial_control.profile_activation_state.activation_revision=%s",
                    (instance_id, new_revision, profile_revision, state,
                     json.dumps([item["source_id"] for item in plan["sources"]]),
                     plan["plan_sha256"], actor.strip(), command_id, actual_revision),
                )
                if current and cursor.rowcount != 1:
                    raise RegistryError("ACTIVATION_REVISION_CONFLICT")
                if state == "paused":
                    cursor.execute(
                        "SELECT editorial_control.complete_source_poll_pause(%s,%s,%s,%s)",
                        (str(uuid.uuid4()), command_id, instance_id, new_revision),
                    )
        return {**plan, "activation_revision": new_revision, "result": "updated"}
    except RegistryError:
        raise
    except Exception as exc:
        raise RegistryError("ACTIVATION_COMMIT_UNKNOWN") from exc


def get_source_polling_activation(connection, instance_id: str) -> dict[str, Any] | None:
    """Read the current poll-only activation; missing state is safely paused."""
    profile = get_current_profile(connection, instance_id)
    if profile is None:
        return None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT activation_revision, profile_revision, state, source_ids, plan_sha256, "
            "actor, command_id FROM editorial_control.profile_activation_state "
            "WHERE instance_id=%s", (instance_id,),
        )
        row = cursor.fetchone()
    if row is None:
        return {"instance_id": instance_id, "profile_revision": profile["revision"],
                "activation_revision": 0, "state": "paused", "source_ids": [],
                "plan_sha256": None, "actor": None, "command_id": None,
                "pause_pending": False, "pending_pause": None, "in_flight_polls": 0,
                "active_poll_leases": []}
    source_ids = row[3]
    if isinstance(source_ids, str):
        source_ids = json.loads(source_ids)
    if row[2] not in {"paused", "polling"} or not isinstance(source_ids, list):
        raise RegistryError("ACTIVATION_STATE_CORRUPT")
    if row[2] == "polling" and row[1] != profile["revision"]:
        raise RegistryError("ACTIVATION_PROFILE_REVISION_CONFLICT")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT command_id::text,expected_profile_revision,expected_activation_revision,actor,created_at "
            "FROM editorial_control.source_poll_pause_requests "
            "WHERE instance_id=%s AND state='pending' ORDER BY created_at LIMIT 1", (instance_id,),
        )
        pending_row = cursor.fetchone()
        cursor.execute(
            "SELECT poll_id::text,source_id,activation_revision,profile_revision,created_at "
            "FROM editorial_control.source_poll_leases "
            "WHERE instance_id=%s AND state='active' ORDER BY created_at,poll_id",
            (instance_id,),
        )
        active_leases = [
            {"poll_id": item[0], "source_id": item[1], "activation_revision": item[2],
             "profile_revision": item[3], "created_at": item[4]}
            for item in cursor.fetchall()
        ]
    return {"instance_id": instance_id, "activation_revision": row[0],
            "profile_revision": row[1], "state": row[2], "source_ids": source_ids,
            "plan_sha256": row[4], "actor": row[5],
            "command_id": str(row[6]) if row[6] else None,
            "pause_pending": pending_row is not None,
            "pending_pause": ({"command_id": pending_row[0],
                               "expected_profile_revision": pending_row[1],
                               "expected_activation_revision": pending_row[2],
                               "actor": pending_row[3], "created_at": pending_row[4]}
                              if pending_row else None),
            "in_flight_polls": len(active_leases),
            "active_poll_leases": active_leases}


def issue_source_poll_admission_assertion(connection, *, request_id: str, poll_id: str,
                                          source_id: str, activation: dict[str, Any],
                                          admission_receipt: dict[str, Any],
                                          reissue_of: str | None = None) -> dict[str, Any]:
    """Persist the issuer's verified admission as a short-lived, idempotent assertion."""
    try:
        normalized_request_id = str(uuid.UUID(request_id))
        normalized_poll_id = str(uuid.UUID(poll_id))
    except (TypeError, ValueError, AttributeError):
        raise RegistryError("POLL_ADMISSION_REQUEST_ID_INVALID") from None
    normalized_parent = None
    if reissue_of is not None:
        try:
            normalized_parent = str(uuid.UUID(reissue_of))
        except (TypeError, ValueError, AttributeError):
            raise RegistryError("POLL_ADMISSION_REISSUE_ID_INVALID") from None
        expected_child = str(uuid.uuid5(
            uuid.NAMESPACE_URL, "max-postiz-news-poll-reissue:" + normalized_parent))
        if normalized_request_id != expected_child:
            raise RegistryError("POLL_ADMISSION_REISSUE_ID_INVALID")
    elif normalized_request_id != normalized_poll_id:
        raise RegistryError("POLL_ADMISSION_REQUEST_BINDING_INVALID")
    if (not isinstance(source_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", source_id)
            or not isinstance(activation, dict)
            or type(activation.get("activation_revision")) is not int
            or activation["activation_revision"] < 1
            or not isinstance(activation.get("profile_revision"), str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", activation["profile_revision"])):
        raise RegistryError("POLL_ADMISSION_REQUEST_INVALID")
    from storage_admission import valid_durable_admission_receipt

    receipt_instance = (admission_receipt.get("instance_id")
                        if isinstance(admission_receipt, dict) else None)
    if (not isinstance(receipt_instance, str)
            or not valid_durable_admission_receipt(
                admission_receipt, operation="new_collection", instance_id=receipt_instance,
                profile="news")):
        raise RegistryError("POLL_ADMISSION_RECEIPT_INVALID")
    receipt_raw = json.dumps(admission_receipt, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False)
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT status,assertion_id,admission_state,reason_code "
                "FROM editorial_control.issue_source_poll_admission_assertion("
                "%s,%s,%s,%s,%s,%s::jsonb,%s)",
                (normalized_request_id, normalized_poll_id, source_id,
                 activation["activation_revision"], activation["profile_revision"],
                 receipt_raw, normalized_parent),
            )
            status, assertion_id, admission_state, reason_code = cursor.fetchone()
    return {"status": status, "assertion_id": str(assertion_id) if assertion_id else None,
            "request_id": normalized_request_id, "poll_id": normalized_poll_id,
            "admission_state": admission_state, "reason_code": reason_code}


def begin_source_poll_lease(connection, *, instance_id: str, activation: dict[str, Any],
                            source_id: str, poll_id: str, assertion_id: str) -> dict[str, Any]:
    """Consume a scoped issuer assertion atomically with the durable lease."""
    try:
        normalized_poll_id = str(uuid.UUID(poll_id))
        normalized_assertion_id = str(uuid.UUID(assertion_id))
    except (TypeError, ValueError, AttributeError):
        raise RegistryError("POLL_LEASE_ID_INVALID") from None
    if (not isinstance(source_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", source_id)
            or not isinstance(activation, dict)
            or type(activation.get("activation_revision")) is not int
            or activation["activation_revision"] < 1
            or not isinstance(activation.get("profile_revision"), str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", activation["profile_revision"])):
        raise RegistryError("POLL_LEASE_REQUEST_INVALID")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT editorial_control.create_source_poll_lease(%s,%s,%s,%s,%s,%s,%s::uuid)",
                (str(uuid.uuid4()), instance_id, normalized_poll_id, source_id,
                 activation.get("activation_revision"), activation.get("profile_revision"),
                 normalized_assertion_id),
            )
            status = cursor.fetchone()[0]
            if status == "leased":
                cursor.execute(
                    "SELECT admission_receipt FROM editorial_control.source_poll_lease_events "
                    "WHERE instance_id=%s AND poll_id=%s AND state='active'",
                    (instance_id, normalized_poll_id),
                )
                rows = cursor.fetchall()
                receipt = rows[0][0] if len(rows) == 1 else None
                if isinstance(receipt, str):
                    try:
                        receipt = json.loads(receipt)
                    except (TypeError, ValueError):
                        receipt = None
                from storage_admission import valid_durable_admission_receipt

                if not valid_durable_admission_receipt(
                        receipt, operation="new_collection", instance_id=instance_id,
                        profile="news"):
                    status = "lease_unknown"
                    error_code = "POLL_ADMISSION_RECEIPT_READBACK_INVALID"
                else:
                    error_code = None
            else:
                receipt = None
                error_code = None
    result = {"status": status,
              "poll_id": normalized_poll_id if status in {"leased", "lease_unknown"} else None,
              "instance_id": instance_id}
    if status == "leased":
        result["admission_receipt"] = receipt
    if error_code is not None:
        result["error_code"] = error_code
    return result


def finish_source_poll_lease(connection, *, instance_id: str, poll_id: str,
                             outcome: str) -> dict[str, Any]:
    """Close a lease only after the corresponding NEWS outcome commit is confirmed."""
    try:
        normalized_poll_id = str(uuid.UUID(poll_id))
    except (TypeError, ValueError, AttributeError):
        raise RegistryError("POLL_LEASE_ID_INVALID") from None
    if outcome not in {"success", "failure", "not_modified", "aborted"}:
        raise RegistryError("POLL_LEASE_OUTCOME_INVALID")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT editorial_control.finish_source_poll_lease(%s,%s,%s,%s)",
                (str(uuid.uuid4()), instance_id, normalized_poll_id, outcome),
            )
            terminal_state = cursor.fetchone()[0]
    result = {"status": "aborted" if terminal_state == "aborted" else "committed",
              "outcome": outcome}
    return result


@contextmanager
def source_polling_commit_fence(connection, instance_id: str):
    """Hold the control-plane activation lock until one NEWS commit is complete.

    Activation/profile writers acquire the matching transaction-level exclusive
    advisory lock. The shared session lock is held only across the final
    activation read and NEWS commit, never across network fetches.
    """
    acquired = False
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_lock_shared(hashtextextended(%s, 0))",
                (instance_id,),
            )
        acquired = True
        activation = get_source_polling_activation(connection, instance_id)
        if activation is None:
            raise RegistryError("ACTIVATION_FENCE_INSTANCE_UNKNOWN")
        yield activation
    finally:
        if acquired:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_unlock_shared(hashtextextended(%s, 0))",
                    (instance_id,),
                )
                row = cursor.fetchone()
            if not row or row[0] is not True:
                raise RegistryError("ACTIVATION_FENCE_RELEASE_FAILED")


def bind_target(connection, *, command_id: str, actor: str, platform: str,
                 target_id: str, instance_id: str) -> dict[str, str]:
    """Claim a physical target for one paused instance; bindings are not released here."""
    try:
        command_id = str(uuid.UUID(command_id))
    except (AttributeError, TypeError, ValueError):
        raise RegistryError("COMMAND_ID_INVALID") from None
    if platform not in {"max", "telegram"}:
        raise RegistryError("PLATFORM_INVALID")
    if not isinstance(target_id, str) or not target_id.strip() or len(target_id) > 256:
        raise RegistryError("TARGET_ID_INVALID")
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
        raise RegistryError("ACTOR_INVALID")
    if not isinstance(instance_id, str) or not instance_id.strip():
        raise RegistryError("INSTANCE_ID_INVALID")

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                           (f"{platform}:{target_id}",))
            cursor.execute(
                "SELECT platform, target_id, instance_id, actor FROM editorial_control.target_binding_commands "
                "WHERE command_id=%s", (command_id,),
            )
            prior = cursor.fetchone()
            if prior:
                if prior != (platform, target_id, instance_id, actor):
                    raise RegistryError("COMMAND_ID_REUSED")
                return {"platform": platform, "target_id": target_id,
                        "instance_id": instance_id, "result": "idempotent"}

            cursor.execute("SELECT 1 FROM editorial_control.instances WHERE instance_id=%s FOR UPDATE",
                           (instance_id,))
            if cursor.fetchone() is None:
                raise RegistryError("INSTANCE_UNKNOWN")
            cursor.execute(
                "SELECT instance_id FROM editorial_control.target_bindings "
                "WHERE platform=%s AND target_id=%s", (platform, target_id),
            )
            owner = cursor.fetchone()
            if owner and owner[0] != instance_id:
                raise RegistryError("TARGET_ALREADY_OWNED")
            result = "already_owned" if owner else "bound"
            if not owner:
                cursor.execute(
                    "INSERT INTO editorial_control.target_bindings "
                    "(platform, target_id, instance_id, command_id) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (platform, target_id) DO NOTHING",
                    (platform, target_id, instance_id, command_id),
                )
                if cursor.rowcount != 1:
                    # The unique key also covers owners hidden by row-level security.
                    raise RegistryError("TARGET_ALREADY_OWNED")
            cursor.execute(
                "INSERT INTO editorial_control.target_binding_commands "
                "(command_id, platform, target_id, instance_id, actor) VALUES (%s, %s, %s, %s, %s)",
                (command_id, platform, target_id, instance_id, actor),
            )
    return {"platform": platform, "target_id": target_id,
            "instance_id": instance_id, "result": result}
