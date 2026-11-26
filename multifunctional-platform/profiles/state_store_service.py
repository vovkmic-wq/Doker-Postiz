"""Contract-bound PostgreSQL state-store API (C03) for Recept recipes-v1."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator, FormatChecker

CONTRACT_VERSION = "1"
CONTRACT_SHA256 = "3b875bf7becfc468df530ec55942b4d149e334460e24cf91761a3949800f5ed9"
MAX_BODY_BYTES = 16 * 1024 * 1024
SERVICE_SUBJECT = re.compile(r"^[a-z][a-z0-9._:-]{0,127}$")
SUPPORTED = {
    "state.ack_outbox", "state.inspect_command", "state.inspect_outbox",
    "state.list", "state.read", "state.read_audit", "state.read_outbox",
    "state.write",
}
ROLE_KINDS = {
    "S01": {"command", "pause", "settings", "approval", "recipe"},
    "S02": {"workflow", "policy", "approval"},
    "S07": {"source", "recipe", "workflow"},
    "S08": {"recipe", "workflow"},
    "S09": {"recipe", "workflow"},
    "S10": {"recipe", "workflow"},
    "S11": {"recipe", "correction", "workflow"},
    "S18": {"recipe", "workflow"},
    "S19": {"reserve", "workflow"},
    "S20": {"slot", "reserve", "quota", "holiday", "workflow"},
    "S21": {"delivery", "slot", "workflow"},
    "S27": {"reader_request"},
    "S28": {"campaign", "workflow"},
}
PERSON_KINDS = {
    "viewer": set(),
    "editor": {"command", "recipe", "approval"},
    "owner": {"settings", "campaign"},
    "operator": {"pause"},
}


class StateStoreError(RuntimeError):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code = code
        self.status = status


def canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise StateStoreError("INVALID_INPUT", 400) from None


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def utc_text(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _encode_cursor(value: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(canonical(value)).decode("ascii").rstrip("=")


def _decode_cursor(value: str, *, kind: str) -> dict[str, Any]:
    try:
        parsed = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
    except (ValueError, json.JSONDecodeError):
        raise StateStoreError("INVALID_INPUT", 400) from None
    if not isinstance(parsed, dict) or parsed.get("kind") != kind:
        raise StateStoreError("INVALID_INPUT", 400)
    return parsed


def _load_contract(directory: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    names = ("ROLE_HANDOFFS.json", "openapi.json", "schemas.json")
    expected = {
        "ROLE_HANDOFFS.json": "8f8e651a0118cd3cd780606dfee94b078e45a235f6d291ee1cae50c48c5f612e",
        "openapi.json": "df85859ca0bec293c78f273051a55ac7a97e1049de3ee5813aae0c22366d5492",
        "schemas.json": "0b7f1a5cddc23d6c06417adebf991cbfc4115e537da2db33369215922bfbe30a",
    }
    try:
        data = {name: (directory / name).read_bytes() for name in names}
        if any(hashlib.sha256(data[name]).hexdigest() != expected[name] for name in names):
            raise ValueError
        handoffs, openapi, schemas = (json.loads(data[name]) for name in names)
    except (OSError, ValueError, json.JSONDecodeError):
        raise RuntimeError("S03_CONTRACT_HASH_MISMATCH") from None
    if (handoffs.get("contract_sha256") != CONTRACT_SHA256
            or openapi.get("x-contract-sha256") != CONTRACT_SHA256
            or openapi.get("info", {}).get("version") != "1.2.0"):
        raise RuntimeError("S03_CONTRACT_DIGEST_MISMATCH")
    return handoffs, openapi, schemas


def _load_credentials(value: Any, handoffs: dict[str, Any]) -> dict[str, dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise RuntimeError("S03_CREDENTIALS_INVALID")
    result: dict[str, dict[str, str]] = {}
    for item in value:
        if not isinstance(item, dict) or set(item) != {"token_sha256", "role", "subject"}:
            raise RuntimeError("S03_CREDENTIALS_INVALID")
        token_hash, role, subject = (item.get(k) for k in ("token_sha256", "role", "subject"))
        if (not isinstance(token_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", token_hash)
                or role not in handoffs.get("roles", {}) or role == "S03"
                or not isinstance(subject, str) or not SERVICE_SUBJECT.fullmatch(subject)
                or token_hash in result):
            raise RuntimeError("S03_CREDENTIALS_INVALID")
        result[token_hash] = {"role": role, "subject": subject}
    return result


def _load_pin_keys(value: Any) -> dict[str, Any]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not isinstance(value, dict) or set(value) != {"keys"} or not isinstance(value["keys"], dict):
        raise RuntimeError("S03_PIN_KEYS_INVALID")
    result = {}
    for key_id, pem in value["keys"].items():
        if not isinstance(key_id, str) or not isinstance(pem, str):
            raise RuntimeError("S03_PIN_KEYS_INVALID")
        try:
            key = serialization.load_pem_public_key(pem.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise RuntimeError("S03_PIN_KEYS_INVALID") from None
        if not isinstance(key, Ed25519PublicKey):
            raise RuntimeError("S03_PIN_KEYS_INVALID")
        result[key_id] = key
    if not result:
        raise RuntimeError("S03_PIN_KEYS_INVALID")
    return result


def _record_to_entry(row: dict[str, Any]) -> dict[str, Any]:
    return {"kind": row["kind"], "id": row["resource_id"], "revision": row["revision"],
            "record_hash": row["record_hash"].strip(), "updated_at": utc_text(row["updated_at"]),
            "record": row["record"]}


class PostgresStateStore:
    """Transactional C03 repository. DDL is installed only by explicit migration."""

    def __init__(self, connection_factory: Callable[[], Any], pin_keys: dict[str, Any] | None = None):
        self.connection_factory = connection_factory
        self.pin_keys = pin_keys or {}

    def ready(self) -> bool:
        with self.connection_factory() as conn, conn.cursor() as cur:
            cur.execute("SELECT version FROM s03.schema_version WHERE version = 1")
            return cur.fetchone() is not None

    def read(self, resource: dict[str, str], revision: int | None = None) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            if revision is None:
                cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_head WHERE kind=%s AND resource_id=%s",
                            (resource["kind"], resource["id"]))
            else:
                cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_revision WHERE kind=%s AND resource_id=%s AND revision=%s",
                            (resource["kind"], resource["id"], revision))
            row = cur.fetchone()
        return {"state": "found", "entry": _record_to_entry(row)} if row else {"state": "missing"}

    def inspect_command(self, command_id: str, principal: dict[str, str]) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT principal_role,principal_subject,receipt FROM s03.command_receipt WHERE command_id=%s",
                        (command_id,))
            row = cur.fetchone()
        if not row:
            return {"state": "missing"}
        if row["principal_role"] != principal["role"] or row["principal_subject"] != principal["subject"]:
            raise StateStoreError("ACCESS_DENIED", 403)
        return {"state": "applied", "receipt": row["receipt"]}

    def list(self, kind: str, limit: int, cursor: str | None) -> dict[str, Any]:
        after = ""
        if cursor:
            decoded = _decode_cursor(cursor, kind="resource")
            if decoded.get("resource_kind") != kind or not isinstance(decoded.get("id"), str):
                raise StateStoreError("INVALID_INPUT", 400)
            after = decoded["id"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_head WHERE kind=%s AND resource_id>%s ORDER BY resource_id LIMIT %s",
                        (kind, after, limit + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_cursor({"kind": "resource", "resource_kind": kind,
                                          "id": rows[-1]["resource_id"]})
        reply = {"entries": [_record_to_entry(row) for row in rows]}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def write(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        actor = request["actor"]
        role = principal["role"]
        if actor["kind"] == "service":
            if actor["role"] != role or actor["identity"] != principal["subject"]:
                raise StateStoreError("ACCESS_DENIED", 403)
            allowed_kinds = ROLE_KINDS.get(role, set())
        elif role != "S01":
            raise StateStoreError("ACCESS_DENIED", 403)
        else:
            allowed_kinds = PERSON_KINDS.get(actor["role"], set())
        if any(change["kind"] not in allowed_kinds for change in request["changes"]):
            raise StateStoreError("ACCESS_DENIED", 403)
        new_asset_refs = {(ref["asset_id"], ref["revision"], ref["sha256"])
                          for change in request["changes"] for ref in _collect_evidence(change["record"])}
        allowed_tasks = set(next(r for r in _ROLE_RECORDS if r["role"] == role)["tasks"])
        if any(item["envelope"]["task_type"] not in allowed_tasks for item in request["outbox"]):
            raise StateStoreError("ACCESS_DENIED", 403)
        command_hash = _command_hash(request)
        if not hmac.compare_digest(command_hash, request["command_hash"]):
            raise StateStoreError("HASH_MISMATCH", 400)
        if len({(c["kind"], c["id"]) for c in request["changes"]}) != len(request["changes"]):
            raise StateStoreError("INVALID_INPUT", 400)

        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("command:" + request["command_id"],))
            actor_key = (role, principal["subject"])
            cur.execute("SELECT command_hash,principal_role,principal_subject,receipt FROM s03.command_receipt WHERE command_id=%s FOR UPDATE",
                        (request["command_id"],))
            prior = cur.fetchone()
            if prior:
                if (prior["principal_role"], prior["principal_subject"]) != actor_key:
                    raise StateStoreError("ACCESS_DENIED", 403)
                if prior["command_hash"].strip() != command_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                return prior["receipt"]

            if actor["kind"] == "service":
                # Active grant validation is deliberately fail-closed until the
                # C03 bind/renew/revoke endpoints and claim projection ship.
                raise StateStoreError("CLAIM_BARRIER_UNAVAILABLE", 503)

            verified_asset_refs = _verify_pin_receipts(request.get("asset_pin_receipts", []), self.pin_keys)
            if not new_asset_refs.issubset(verified_asset_refs):
                raise StateStoreError("ASSET_PIN_REQUIRED", 409)

            changes = sorted(request["changes"], key=lambda item: (item["kind"], item["id"]))
            current_rows: dict[tuple[str, str], dict[str, Any] | None] = {}
            for change in changes:
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                            (change["kind"] + ":" + change["id"],))
                cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_head WHERE kind=%s AND resource_id=%s FOR UPDATE",
                            (change["kind"], change["id"]))
                current = cur.fetchone()
                current_rows[(change["kind"], change["id"])] = current
                actual = current["revision"] if current else 0
                if actual != change["expected_revision"]:
                    raise StateStoreError("REVISION_CONFLICT", 409)

            committed_at = datetime.now(timezone.utc)
            audit_id = "audit-" + uuid.uuid4().hex
            resource_receipts = []
            for change in changes:
                key = (change["kind"], change["id"])
                revision = change["expected_revision"] + 1
                record = change["record"]
                if change["kind"] == "recipe" and record.get("revision") != revision:
                    raise StateStoreError("INVARIANT_VIOLATION", 409)
                record_hash = digest(record)
                entry = {"kind": change["kind"], "id": change["id"], "revision": revision,
                         "record_hash": record_hash, "updated_at": utc_text(committed_at),
                         "record": record}
                _validate_schema(entry, "CoreStateEntry")
                current = current_rows[key]
                if current:
                    cur.execute("UPDATE s03.resource_head SET revision=%s,record_hash=%s,record=%s,updated_at=%s WHERE kind=%s AND resource_id=%s",
                                (revision, record_hash, _jsonb(record), committed_at, *key))
                else:
                    cur.execute("INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record,updated_at) VALUES(%s,%s,%s,%s,%s,%s)",
                                (*key, revision, record_hash, _jsonb(record), committed_at))
                cur.execute("INSERT INTO s03.resource_revision(kind,resource_id,revision,record_hash,record,updated_at,command_id,audit_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                            (*key, revision, record_hash, _jsonb(record), committed_at, request["command_id"], audit_id))
                resource_receipts.append({"resource": {"kind": change["kind"], "id": change["id"]},
                                          "revision": revision, "record_hash": record_hash})
                details_hash = digest({"command_id": request["command_id"], "mutation": change,
                                       "result_revision": revision, "result_hash": record_hash})
                evidence = _collect_evidence(record)
                cur.execute("INSERT INTO s03.audit_event(audit_id,action_id,command_id,actor,kind,resource_id,action,at,trace_id,details_hash,evidence) VALUES(%s,%s,%s,%s,%s,%s,'state_write',%s,%s,%s,%s)",
                            (audit_id, request["command_id"], request["command_id"], _jsonb(actor),
                             *key, committed_at, request["trace_id"], details_hash, _jsonb(evidence)))

            event_ids = []
            for item in request["outbox"]:
                _validate_schema(item, "CoreOutboxJob")
                cur.execute("SELECT event_id,idempotency_key,envelope FROM s03.outbox_event WHERE event_id=%s OR idempotency_key=%s FOR UPDATE",
                            (item["event_id"], item["idempotency_key"]))
                existing = cur.fetchone()
                if existing:
                    if (existing["event_id"] != item["event_id"]
                            or existing["idempotency_key"] != item["idempotency_key"]
                            or existing["envelope"] != item["envelope"]):
                        raise StateStoreError("INPUT_CONFLICT", 409)
                    raise StateStoreError("INPUT_CONFLICT", 409)
                cur.execute("INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                            (item["event_id"], item["idempotency_key"], item["resource"]["kind"],
                             item["resource"]["id"], _jsonb(item["envelope"]),
                             _parse_utc(item["available_at"]), item["priority"]))
                event_ids.append(item["event_id"])

            receipt = {"command_id": request["command_id"], "command_hash": command_hash,
                       "audit_id": audit_id, "committed_at": utc_text(committed_at),
                       "resources": resource_receipts, "outbox_event_ids": event_ids}
            _validate_schema(receipt, "CoreCommitReceipt")
            cur.execute("INSERT INTO s03.command_receipt(command_id,command_hash,principal_role,principal_subject,actor,receipt,committed_at) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                        (request["command_id"], command_hash, role, principal["subject"],
                         _jsonb(actor), _jsonb(receipt), committed_at))
            return receipt

    def read_audit(self, resource: dict[str, str], limit: int, cursor: str | None) -> dict[str, Any]:
        after = 0
        if cursor:
            decoded = _decode_cursor(cursor, kind="audit")
            if isinstance(decoded.get("sequence"), bool) or not isinstance(decoded.get("sequence"), int):
                raise StateStoreError("INVALID_INPUT", 400)
            after = decoded["sequence"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT sequence,audit_id,action_id,actor,kind,resource_id,action,at,trace_id,details_hash,evidence FROM s03.audit_event WHERE kind=%s AND resource_id=%s AND sequence>%s ORDER BY sequence LIMIT %s",
                        (resource["kind"], resource["id"], after, limit + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_cursor({"kind": "audit", "sequence": rows[-1]["sequence"]})
        entries = [{"audit_id": r["audit_id"], "action_id": r["action_id"], "actor": r["actor"],
                    "resource": {"kind": r["kind"], "id": r["resource_id"]}, "action": r["action"],
                    "at": utc_text(r["at"]), "trace_id": r["trace_id"],
                    "details_hash": r["details_hash"].strip(), "evidence": r["evidence"]} for r in rows]
        reply = {"entries": entries}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def read_outbox(self, limit: int, cursor: str | None) -> dict[str, Any]:
        after = 0
        if cursor:
            decoded = _decode_cursor(cursor, kind="outbox")
            if not isinstance(decoded.get("position"), int):
                raise StateStoreError("INVALID_INPUT", 400)
            after = decoded["position"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT position,event_id,idempotency_key,kind,resource_id,envelope,available_at,priority,committed_at,acked_at FROM s03.outbox_event WHERE position>%s ORDER BY position LIMIT %s",
                        (after, limit + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_cursor({"kind": "outbox", "position": rows[-1]["position"]})
        entries = [{"job": {"event_id": r["event_id"], "idempotency_key": r["idempotency_key"],
                             "resource": {"kind": r["kind"], "id": r["resource_id"]},
                             "envelope": r["envelope"], "available_at": utc_text(r["available_at"]),
                             "priority": r["priority"]}, "committed_at": utc_text(r["committed_at"]),
                    "position": r["position"]}
                   for r in rows]
        reply = {"entries": entries}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def inspect_outbox(self, event_id: str) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT position,event_id,idempotency_key,kind,resource_id,envelope,available_at,priority,committed_at,acked_at FROM s03.outbox_event WHERE event_id=%s",
                        (event_id,))
            row = cur.fetchone()
        if not row:
            return {"state": "missing"}
        job = {"event_id": row["event_id"], "idempotency_key": row["idempotency_key"],
               "resource": {"kind": row["kind"], "id": row["resource_id"]},
               "envelope": row["envelope"], "available_at": utc_text(row["available_at"]),
               "priority": row["priority"]}
        entry = {"job": job, "committed_at": utc_text(row["committed_at"]), "position": row["position"]}
        return {"state": "found", "entry": entry}

    def ack_outbox(self, request: dict[str, Any]) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT event_id,idempotency_key,envelope,acked_at,ack_job_id,ack_input_hash FROM s03.outbox_event WHERE event_id=%s FOR UPDATE",
                        (request["event_id"],))
            row = cur.fetchone()
            if not row:
                raise StateStoreError("RESOURCE_NOT_FOUND", 404)
            if (row["idempotency_key"] != request["idempotency_key"]
                    or row["envelope"].get("job_id") != request["job_id"]
                    or row["envelope"].get("input_hash") != request["input_hash"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            acked_at = row["acked_at"] or datetime.now(timezone.utc)
            if not row["acked_at"]:
                cur.execute("UPDATE s03.outbox_event SET acked_at=%s,ack_job_id=%s,ack_input_hash=%s WHERE event_id=%s",
                            (acked_at, request["job_id"], request["input_hash"], request["event_id"]))
            elif (row["ack_job_id"], row["ack_input_hash"]) != (request["job_id"], request["input_hash"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            return {"event_id": request["event_id"], "job_id": request["job_id"],
                    "acked_at": utc_text(acked_at)}


def _dict_row():
    from psycopg.rows import dict_row
    return dict_row


def _jsonb(value: Any):
    from psycopg.types.json import Jsonb
    return Jsonb(value)


def _parse_utc(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise StateStoreError("INVALID_INPUT", 400) from None
    if result.tzinfo is None:
        raise StateStoreError("INVALID_INPUT", 400)
    return result.astimezone(timezone.utc)


def _command_hash(request: dict[str, Any]) -> str:
    value = json.loads(canonical(request))
    value.pop("command_hash", None)
    for receipt in value.get("asset_pin_receipts", []):
        receipt.pop("signature", None)
    return digest(value)


def _collect_evidence(value: Any) -> list[dict[str, Any]]:
    result: dict[tuple[str, int, str], dict[str, Any]] = {}
    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if set(node) == {"asset_id", "revision", "sha256"}:
                key = (node["asset_id"], node["revision"], node["sha256"])
                result[key] = node
            else:
                for child in node.values():
                    visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(value)
    return list(result.values())[:64]


def _verify_pin_receipts(receipts: Any, pin_keys: dict[str, Any]) -> set[tuple[str, int, str]]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not isinstance(receipts, list):
        raise StateStoreError("INVALID_INPUT", 400)
    verified = set()
    for receipt in receipts:
        _validate_schema(receipt, "CoreAssetPinReply")
        key = pin_keys.get(receipt["key_id"])
        if (receipt["issuer"] != "artifact-store" or key is None
                or not isinstance(key, Ed25519PublicKey)):
            raise StateStoreError("ASSET_PIN_INVALID", 409)
        signed = dict(receipt)
        signature_text = signed.pop("signature")
        try:
            signature = base64.urlsafe_b64decode(signature_text + "=" * (-len(signature_text) % 4))
            key.verify(signature, canonical(signed))
        except (ValueError, InvalidSignature):
            raise StateStoreError("ASSET_PIN_INVALID", 409) from None
        asset = receipt["pin"]["asset"]
        verified.add((asset["asset_id"], asset["revision"], asset["sha256"]))
    return verified


_SCHEMA_ROOT: dict[str, Any] | None = None
_ROLE_RECORDS: list[dict[str, Any]] = []


def _validate_schema(value: Any, name: str) -> None:
    if _SCHEMA_ROOT is None:
        raise RuntimeError("S03_SCHEMA_VALIDATOR_UNINITIALIZED")
    validator = Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": _SCHEMA_ROOT["$defs"]},
                                     format_checker=FormatChecker())
    if any(validator.iter_errors(value)):
        raise StateStoreError("INVALID_INPUT", 400)


def _authorize_read(principal: dict[str, str], kind: str) -> None:
    role = principal["role"]
    if role != "S02" and kind not in ROLE_KINDS.get(role, set()):
        raise StateStoreError("ACCESS_DENIED", 403)


def create_app(*, store: PostgresStateStore, credentials: list[dict[str, Any]],
               contract_dir: Path | None = None) -> FastAPI:
    global _SCHEMA_ROOT, _ROLE_RECORDS
    directory = contract_dir or Path(__file__).parent / "contracts/recipes-v1/specs/integration"
    handoffs, openapi, schemas = _load_contract(directory)
    _SCHEMA_ROOT = schemas
    _ROLE_RECORDS = [{"role": role, "tasks": record.get("may_write_outbox_for", [])}
                     for role, record in handoffs["roles"].items()]
    principal_by_hash = _load_credentials(credentials, handoffs)
    operations = {
        (method.upper(), path): operation
        for path, path_item in openapi["paths"].items()
        for method, operation in path_item.items()
        if operation.get("x-provider") == "S03" and operation.get("operationId") in SUPPORTED
    }
    app = FastAPI(title="Recept S03 State Store", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.supported_operations = tuple(sorted(op["operationId"] for op in operations.values()))
    app.state.missing_operations = sorted(
        operation["operationId"] for path_item in openapi["paths"].values()
        for operation in path_item.values()
        if operation.get("x-provider") == "S03" and operation.get("operationId") not in SUPPORTED
    )

    async def dispatch(request: Request) -> JSONResponse:
        operation = operations.get((request.method, request.url.path))
        if not operation:
            return JSONResponse({"code": "OPERATION_UNAVAILABLE", "category": "dependency",
                                 "message": "Operation is not implemented.", "recovery": "operator"}, status_code=501)
        if (request.headers.get("X-Recept-Contract") != CONTRACT_VERSION
                or request.headers.get("X-Recept-Contract-SHA256") != CONTRACT_SHA256):
            return JSONResponse({"code": "CONTRACT_MISMATCH", "category": "validation",
                                 "message": "Contract version or digest does not match.",
                                 "recovery": "fix_input"}, status_code=412)
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not auth[7:] or any(c.isspace() for c in auth[7:]):
            return JSONResponse({"code": "AUTH_REQUIRED", "category": "auth",
                                 "message": "A valid service credential is required.",
                                 "recovery": "operator"}, status_code=401)
        token_hash = hashlib.sha256(auth[7:].encode("utf-8")).hexdigest()
        principal = next((entry for key, entry in principal_by_hash.items()
                          if hmac.compare_digest(key, token_hash)), None)
        if principal is None or principal["role"] not in operation.get("x-callers", []):
            return JSONResponse({"code": "ACCESS_DENIED", "category": "auth",
                                 "message": "The service role cannot call this operation.",
                                 "recovery": "operator"}, status_code=403)
        try:
            raw = await request.body()
            if len(raw) > MAX_BODY_BYTES:
                raise StateStoreError("REQUEST_TOO_LARGE", 413)
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise StateStoreError("INVALID_INPUT", 400)
            schema_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
            schema_name = schema_ref.rsplit("/", 1)[-1]
            _validate_schema(payload, schema_name)
            op_id = operation["operationId"]
            if op_id == "state.read":
                _authorize_read(principal, payload["resource"]["kind"])
                reply = store.read(payload["resource"], payload.get("revision"))
            elif op_id == "state.list":
                _authorize_read(principal, payload["kind"])
                reply = store.list(payload["kind"], payload["limit"], payload.get("cursor"))
            elif op_id == "state.inspect_command":
                reply = store.inspect_command(payload["command_id"], principal)
            elif op_id == "state.write":
                reply = store.write(payload, principal)
            elif op_id == "state.read_audit":
                _authorize_read(principal, payload["resource"]["kind"])
                reply = store.read_audit(payload["resource"], payload["limit"], payload.get("cursor"))
            elif op_id == "state.read_outbox":
                reply = store.read_outbox(payload["limit"], payload.get("cursor"))
            elif op_id == "state.inspect_outbox":
                reply = store.inspect_outbox(payload["event_id"])
            elif op_id == "state.ack_outbox":
                reply = store.ack_outbox(payload)
            else:
                raise StateStoreError("OPERATION_UNAVAILABLE", 501)
            response_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
            _validate_schema(reply, response_ref.rsplit("/", 1)[-1])
            return JSONResponse(reply)
        except StateStoreError as exc:
            category = "validation" if exc.status == 400 else "conflict"
            if exc.status == 403:
                category = "auth"
            if exc.status == 413:
                category = "validation"
            if exc.status == 501:
                category = "dependency"
            recovery = "inspect" if exc.code == "REVISION_CONFLICT" else "fix_input"
            if exc.code == "CLAIM_BARRIER_UNAVAILABLE":
                recovery = "operator"
            return JSONResponse({"code": exc.code, "category": category,
                                 "message": "The state-store operation was rejected.",
                                 "recovery": recovery},
                                status_code=exc.status)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JSONResponse({"code": "INVALID_INPUT", "category": "validation",
                                 "message": "The request body is not valid JSON.",
                                 "recovery": "fix_input"}, status_code=400)
        except Exception:
            return JSONResponse({"code": "STATE_STORE_FAILURE", "category": "dependency",
                                 "message": "The state-store operation could not be confirmed.",
                                 "recovery": "inspect"}, status_code=503)

    for method, path in operations:
        app.add_api_route(path, dispatch, methods=[method], include_in_schema=False)

    @app.get("/health/live")
    def live():
        return {"state": "live"}

    @app.get("/health/ready")
    def ready():
        if app.state.missing_operations:
            raise HTTPException(status_code=503, detail={"code": "S03_INCOMPLETE",
                                                         "missing_operations": app.state.missing_operations})
        try:
            if not store.ready():
                raise RuntimeError
        except Exception:
            raise HTTPException(status_code=503, detail={"code": "STATE_STORE_NOT_READY"}) from None
        return {"state": "ready", "schema_version": 1}

    return app


def _read_secret(path_var: str) -> bytes:
    data = Path(os.environ[path_var]).read_bytes()
    if not data or b"\x00" in data:
        raise RuntimeError("S03_SECRET_INVALID")
    return data


def main() -> int:
    import psycopg
    import uvicorn
    credentials_doc = json.loads(_read_secret("S03_CREDENTIALS_FILE"))
    if not isinstance(credentials_doc, dict) or set(credentials_doc) != {"credentials"}:
        raise RuntimeError("S03_CREDENTIALS_INVALID")
    dsn = _read_secret("S03_DATABASE_DSN_FILE").decode("utf-8").strip()
    pin_keys_doc = json.loads(_read_secret("S03_PIN_KEYS_FILE"))
    store = PostgresStateStore(lambda: psycopg.connect(dsn), pin_keys=_load_pin_keys(pin_keys_doc))
    app = create_app(store=store, credentials=credentials_doc["credentials"])
    uvicorn.run(app, host=os.environ.get("S03_HOST", "127.0.0.1"),
                port=int(os.environ.get("S03_PORT", "18003")),
                access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
