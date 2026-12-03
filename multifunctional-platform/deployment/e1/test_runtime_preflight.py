"""Synthetic offline tests for E1 image receipt verification and read-only inspect."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import hashlib
import os
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest


E1 = Path(__file__).parent
sys.path.insert(0, str(E1))
import runtime_preflight as preflight  # noqa: E402 - local deployment module


NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
INSTANCE = "e1-fixture"
PROJECT = "e1-fixture"
SOURCES = {
    "compose.postiz-runtime.yaml": b"postiz compose fixture\n",
    "compose.editorial-runtime.yaml": b"editorial compose fixture\n",
}
PRIVATE = Ed25519PrivateKey.from_private_bytes(b"e1-test-key".ljust(32, b"."))
ATTACKER = Ed25519PrivateKey.from_private_bytes(b"attacker-key".ljust(32, b"."))
PUBLIC = PRIVATE.public_key()
PUBLIC_RAW = PUBLIC.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
KEY_ID = "synthetic-e1-test-key"
POLICY_SHA = "9" * 64
PINS = {
    "key_id": KEY_ID,
    "policy_sha256": POLICY_SHA,
    "docker_cli_sha256": "8" * 64,
    "public_key_sha256": hashlib.sha256(PUBLIC_RAW).hexdigest(),
    "public_key": PUBLIC,
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _make_fixture(*, receipt_mutator=None, image_mutator=None):
    images = {
        service: f"example.invalid/{service}@sha256:{index:064x}"
        for index, service in enumerate(sorted(preflight.EXPECTED_SERVICES), start=1)
    }
    if image_mutator:
        image_mutator(images)
    compose = {"name": PROJECT, "services": {name: {"image": image} for name, image in images.items()}}
    merged = _canonical(compose)
    receipts = {}
    for service, image in images.items():
        digest = image.rsplit("sha256:", 1)[-1]
        payload = {
            "approval": "approved", "service": service, "image": image,
            "image_digest": digest, "local_image_id": "sha256:" + f"{service.encode()[0]:02x}" * 32,
            "agent_version": "0.15.28", "instance_id": INSTANCE, "project": PROJECT,
            "merged_compose_sha256": _sha(merged),
            "compose_sources": {name: _sha(data) for name, data in SOURCES.items()},
            "expires_at": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        }
        envelope = {"schema_version": 1, "policy_sha256": POLICY_SHA, "payload": payload}
        signature = PRIVATE.sign(_canonical(envelope))
        envelope["signature"] = {
            "algorithm": "Ed25519", "key_id": KEY_ID,
            "value": base64.b64encode(signature).decode("ascii"),
        }
        if receipt_mutator:
            receipt_mutator(service, envelope)
        receipts[service] = _canonical(envelope)
    return merged, receipts


@pytest.fixture(autouse=True)
def _pins(monkeypatch):
    monkeypatch.setattr(preflight, "_trusted_pins", lambda: dict(PINS))
    monkeypatch.setattr(preflight, "_utc_now", lambda: NOW)


def _inspect_factory():
    observed = []

    def inspect(image: str) -> str:
        observed.append(image)
        service = image.split("@")[0].rsplit("/", 1)[-1]
        return "sha256:" + f"{service.encode()[0]:02x}" * 32

    return observed, inspect


def test_valid_receipts_inspect_exactly_eight_local_images():
    merged, receipts = _make_fixture()
    observed, inspect = _inspect_factory()
    # Inject only the inspect boundary; production also checks the fixed CLI hash.
    result = preflight._runtime_preflight_with_test_inspector(
        merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
        instance_id=INSTANCE, project=PROJECT, inspector=inspect,
    )
    assert result["status"] == "synthetic_inspection_only_not_live"
    assert len(observed) == 8
    assert {item.split("@")[0].rsplit("/", 1)[-1] for item in observed} == preflight.EXPECTED_SERVICES


def test_expiry_is_rechecked_against_internal_clock_and_caller_cannot_override():
    expiry = (NOW + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")

    def receipt_mutator(service, envelope):
        if service == "postiz":
            envelope["payload"]["expires_at"] = expiry
            unsigned = {key: value for key, value in envelope.items() if key != "signature"}
            envelope["signature"]["value"] = base64.b64encode(PRIVATE.sign(_canonical(unsigned))).decode()

    merged, receipts = _make_fixture(receipt_mutator=receipt_mutator)
    preflight._runtime_preflight_with_test_inspector(
        merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
        instance_id=INSTANCE, project=PROJECT, inspector=lambda image: _expected_id(image),
    )
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(preflight, "_utc_now", lambda: NOW + timedelta(minutes=2))
        calls = []
        with pytest.raises(preflight.RuntimePreflightError) as error:
            preflight._runtime_preflight_with_test_inspector(
                merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
                instance_id=INSTANCE, project=PROJECT,
                inspector=lambda image: calls.append(image) or _expected_id(image),
            )
        assert error.value.code == "E1_PREFLIGHT_RECEIPT_EXPIRED"
        assert calls == []
    finally:
        monkeypatch.undo()
    with pytest.raises(TypeError):
        preflight.runtime_preflight(
            merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT, inspector=lambda _image: "sha256:" + "a" * 64,
        )
    with pytest.raises(TypeError):
        preflight.runtime_preflight(
            merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT, now=NOW,
        )


def _expected_id(image: str) -> str:
    service = image.split("@")[0].rsplit("/", 1)[-1]
    return "sha256:" + f"{service.encode()[0]:02x}" * 32


@pytest.mark.parametrize("bad", [
    "placeholder", "missing_receipt", "expired", "bad_signature", "wrong_version",
    "wrong_compose", "wrong_policy", "wrong_digest", "wrong_instance", "unapproved",
    "extra_service",
])
def test_static_gate_failure_never_calls_inspector(bad: str):
    def image_mutator(images):
        if bad == "placeholder":
            images["postiz"] = "${POSTIZ_IMAGE:?candidate placeholder}"
        elif bad == "extra_service":
            images["unapproved-service"] = "example.invalid/extra@sha256:" + "a" * 64

    def receipt_mutator(service, envelope):
        if service != "postiz":
            return
        if bad == "expired":
            envelope["payload"]["expires_at"] = "2026-12-03T09:00:00Z"
        elif bad == "wrong_version":
            envelope["payload"]["agent_version"] = "0.15.29"
        elif bad == "wrong_compose":
            envelope["payload"]["merged_compose_sha256"] = "0" * 64
        elif bad == "wrong_policy":
            envelope["policy_sha256"] = "0" * 64
        elif bad == "wrong_digest":
            envelope["payload"]["image_digest"] = "0" * 64
        elif bad == "wrong_instance":
            envelope["payload"]["instance_id"] = "other-instance"
        elif bad == "unapproved":
            envelope["payload"]["approval"] = "pending"
        elif bad == "bad_signature":
            unsigned = {key: value for key, value in envelope.items() if key != "signature"}
            envelope["signature"]["value"] = base64.b64encode(ATTACKER.sign(_canonical(unsigned))).decode()
        # Deliberately do not resign mutated evidence.
    merged, receipts = _make_fixture(receipt_mutator=receipt_mutator, image_mutator=image_mutator)
    if bad == "missing_receipt":
        del receipts["postiz"]
    calls = []

    with pytest.raises(preflight.RuntimePreflightError):
        preflight._runtime_preflight_with_test_inspector(
            merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT,
            inspector=lambda image: calls.append(image) or "sha256:" + "0" * 64,
        )
    assert calls == []


def test_source_bytes_must_match_signed_receipt_and_inspection_is_deferred():
    merged, receipts = _make_fixture()
    changed = dict(SOURCES)
    changed["compose.postiz-runtime.yaml"] = b"changed\n"
    calls = []
    with pytest.raises(preflight.RuntimePreflightError) as error:
        preflight._runtime_preflight_with_test_inspector(
            merged_compose_json=merged, source_inputs=changed, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT,
            inspector=lambda image: calls.append(image) or "sha256:" + "0" * 64,
        )
    assert error.value.code == "E1_PREFLIGHT_RECEIPT_BINDING_MISMATCH"
    assert calls == []


def test_local_image_id_mismatch_fails_after_read_only_inspect():
    merged, receipts = _make_fixture()
    calls = []
    with pytest.raises(preflight.RuntimePreflightError) as error:
        preflight._runtime_preflight_with_test_inspector(
            merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT,
            inspector=lambda image: calls.append(image) or "sha256:" + "0" * 64,
        )
    assert error.value.code == "E1_PREFLIGHT_LOCAL_IMAGE_ID_MISMATCH"
    assert len(calls) == 1


def test_wrong_target_and_wrong_source_inventory_fail_before_inspect():
    merged, receipts = _make_fixture()
    calls = []
    with pytest.raises(preflight.RuntimePreflightError):
        preflight._runtime_preflight_with_test_inspector(
            merged_compose_json=merged, source_inputs={"other.yaml": b"x"}, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT,
            inspector=lambda image: calls.append(image) or "sha256:" + "0" * 64,
        )
    assert calls == []
    with pytest.raises(preflight.RuntimePreflightError):
        preflight._runtime_preflight_with_test_inspector(
            merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
            instance_id=INSTANCE, project="wrong-project",
            inspector=lambda image: calls.append(image) or "sha256:" + "0" * 64,
        )
    assert calls == []


def test_missing_independent_trust_pins_fail_before_inspect(monkeypatch):
    merged, receipts = _make_fixture()
    calls = []

    def missing_pins():
        raise preflight.RuntimePreflightError("E1_PREFLIGHT_TRUST_PINS_UNAVAILABLE")

    monkeypatch.setattr(preflight, "_trusted_pins", missing_pins)
    with pytest.raises(preflight.RuntimePreflightError) as error:
        preflight._runtime_preflight_with_test_inspector(
            merged_compose_json=merged, source_inputs=SOURCES, receipts=receipts,
            instance_id=INSTANCE, project=PROJECT,
            inspector=lambda image: calls.append(image) or "sha256:" + "0" * 64,
        )
    assert error.value.code == "E1_PREFLIGHT_TRUST_PINS_UNAVAILABLE"
    assert calls == []


def test_docker_cli_is_fixed_read_only_and_environment_is_allowlisted():
    assert preflight._docker_argv("example.invalid/postiz@sha256:" + "a" * 64) == [
        "/usr/bin/docker", "image", "inspect", "--format", "{{.Id}}",
        "example.invalid/postiz@sha256:" + "a" * 64,
    ]
    env = preflight._docker_environment()
    assert env == {
        "PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LANG": "C",
        "DOCKER_HOST": "unix:///var/run/docker.sock", "DOCKER_CONFIG": "/nonexistent",
    }
    assert not {"DOCKER_CONTEXT", "COMPOSE_FILE", "COMPOSE_PROFILES", "HTTP_PROXY", "HTTPS_PROXY"} & set(env)
    assert preflight._docker_exec_binding(37) == {
        "executable": "/proc/self/fd/37", "pass_fds": (37,),
    }


def test_inspect_stdout_is_bounded_and_timeout_kills_reader(monkeypatch):
    class ReadySelector:
        def register(self, stream, _events):
            self.stream = stream

        def select(self, _timeout):
            return [(self.stream, preflight.selectors.EVENT_READ)]

        def close(self):
            pass

    monkeypatch.setattr(preflight.selectors, "DefaultSelector", ReadySelector)

    class FakeProcess:
        def __init__(self, fd):
            self.stdout = os.fdopen(fd, "rb", buffering=0)
            self.killed = False
            self.waited = False

        def kill(self):
            self.killed = True

        def wait(self):
            self.waited = True
            return 0

    read_fd, write_fd = os.pipe()
    expected = b"sha256:" + b"a" * 64
    os.write(write_fd, expected)
    os.close(write_fd)
    process = FakeProcess(read_fd)
    try:
        assert preflight._read_bounded_stdout(process) == expected
        assert not process.killed
    finally:
        process.stdout.close()

    read_fd, write_fd = os.pipe()
    os.write(write_fd, b"x" * (preflight.MAX_INSPECT_STDOUT_BYTES + 1))
    os.close(write_fd)
    process = FakeProcess(read_fd)
    try:
        with pytest.raises(preflight.RuntimePreflightError) as error:
            preflight._read_bounded_stdout(process)
        assert error.value.code == "E1_PREFLIGHT_DOCKER_OUTPUT_TOO_LARGE"
        assert process.killed and process.waited
    finally:
        process.stdout.close()

    read_fd, write_fd = os.pipe()
    process = FakeProcess(read_fd)
    try:
        with pytest.raises(preflight.RuntimePreflightError) as error:
            preflight._read_bounded_stdout(process, timeout_seconds=0)
        assert error.value.code == "E1_PREFLIGHT_DOCKER_INSPECT_FAILED"
        assert process.killed and process.waited
    finally:
        process.stdout.close()
        os.close(write_fd)
