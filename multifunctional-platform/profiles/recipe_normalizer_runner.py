"""Container entrypoint and claim loop for the S08 recipe normalizer."""

from __future__ import annotations

import os
import json
import re
import signal
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.request import urlopen

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient
from recipe_normalizer_worker import RecipeNormalizerWorker, RecipeWorkerError
from recipe_rules_asset import C05RecipeRulesAdapter


_WORKER_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_PRINCIPAL = {
    "subject": "recipe-normalizer",
    "read_scopes": ["preparation"],
    "write_scopes": ["preparation"],
}
_HEALTH_STATE_COMMAND_ID = "health-normalizer-state-v1"
_HEALTH_JOB_ID = "health-normalizer-job-v1"
_RECEPT_PEERS = {
    "RECEPT_URL_STATE_STORE": ("state-store", "http://state-store:8000"),
    "RECEPT_URL_JOB_API": ("job-api", "http://job-api:8000"),
    "RECEPT_URL_ARTIFACT_STORE": ("artifact-store", "http://artifact-store:8000"),
}


def recept_services_from_environment(environ: dict[str, str]) -> dict[str, str]:
    """Return the fixed S08 peer map; reject URLs outside the service contract.

    Raises ``RecipeWorkerError`` when an environment override changes a peer.
    """
    services = {}
    for variable, (service, expected_url) in _RECEPT_PEERS.items():
        if environ.get(variable, expected_url) != expected_url:
            raise RecipeWorkerError("RECEPT_PEER_URL_INVALID")
        services[service] = expected_url
    return services


class RecipeNormalizerRunner:
    """Claim only normalize jobs and never retry an unknown API write."""

    def __init__(
        self,
        *,
        client,
        worker,
        worker_id: str,
        lease_seconds: int = 60,
        request_id_factory: Callable[[], str] | None = None,
        wait: Callable[[float], None] = time.sleep,
        journal=None,
    ):
        """Bind the runner to its client, worker, lease, and optional durable claim journal.

        Raises ``RecipeWorkerError`` for an invalid worker identity or lease.
        """
        if not isinstance(worker_id, str) or not _WORKER_ID.fullmatch(worker_id):
            raise RecipeWorkerError("WORKER_ID_INVALID")
        if (
            not isinstance(lease_seconds, int)
            or isinstance(lease_seconds, bool)
            or not 5 <= lease_seconds <= 300
        ):
            raise RecipeWorkerError("WORKER_LEASE_INVALID")
        self.client = client
        self.worker = worker
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.request_id_factory = request_id_factory or (lambda: "claim-" + uuid.uuid4().hex)
        self.wait = wait
        self.journal = journal

    def run_once(self, request_id: str | None = None) -> tuple[dict[str, Any] | None, int, bool]:
        """Claim and process at most one normalize job.

        Returns ``(result, delay_ms, reuse_request_id)``. An activating claim
        reuses its request ID; errors, including unresolved completion state,
        propagate to the caller and are not retried here.
        """
        request_id = request_id or self.request_id_factory()
        claim = self.client.post(
            "jobs.claim",
            {
                "request_id": request_id,
                "task_types": ["normalize"],
                "lease_seconds": self.lease_seconds,
            },
        )
        state = claim.get("state")
        if state == "empty":
            return None, claim["poll_after_ms"], False
        if state == "activating":
            return None, claim["poll_after_ms"], True
        if state != "active":
            raise RecipeWorkerError("CLAIM_RESPONSE_INVALID")
        result = self.worker.execute_active_claim(claim)
        if result["completion"].get("state") == "pending_barrier":
            self._wait_for_terminal(claim, result["completion"]["result_id"])
        return result, 0, False

    def run_forever(self, stop: threading.Event, readiness=None) -> None:
        """Run the claim loop until stopped, persisting an in-flight claim ID.

        The journal owns only the request ID, not job state. Exceptions escape
        to the process supervisor; an uncertain API write is not resubmitted
        under a new ID by this loop.
        """
        request_id = self.journal.load() if self.journal else None
        while not stop.is_set():
            if readiness and not readiness.refresh():
                stop.wait(10)
                continue
            request_id = request_id or self.request_id_factory()
            if not _REQUEST_ID.fullmatch(request_id):
                raise RecipeWorkerError("CLAIM_REQUEST_ID_INVALID")
            if self.journal and self.journal.load() != request_id:
                self.journal.save(request_id)
            result, delay_ms, reuse_request_id = self.run_once(request_id)
            if not reuse_request_id:
                if self.journal:
                    self.journal.clear()
                request_id = None
            if not result and delay_ms:
                stop.wait(delay_ms / 1000)

    def _wait_for_terminal(self, claim: dict[str, Any], result_id: str) -> None:
        """Observe the claimed job's C04 barrier without issuing another completion."""
        job_id = claim["envelope"]["job_id"]
        while True:
            inspected = self.client.post("jobs.inspect", {"by": "job_id", "job_id": job_id})
            if inspected.get("state") != "found" or not isinstance(inspected.get("job"), dict):
                raise RecipeWorkerError("C04_COMPLETION_STATE_UNAVAILABLE")
            job = inspected["job"]
            if job.get("state") in {"succeeded", "rejected"}:
                if job.get("result_id") != result_id:
                    raise RecipeWorkerError("C04_TERMINAL_RESULT_MISMATCH")
                return
            if job.get("state") != "finishing":
                raise RecipeWorkerError("C04_COMPLETION_REQUIRES_RECONCILIATION")
            # A finishing job may be crossing the durable C04 barrier. Observe
            # only; never issue another complete request from this wait loop.
            self.wait(0.5)


class ClaimRequestJournal:
    """Persist one C04 request ID before claim so restarts replay that request."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> str | None:
        """Return the persisted claim request ID, or ``None`` when absent.

        Raises ``RecipeWorkerError`` when the journal is invalid or unreadable.
        """
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise RecipeWorkerError("CLAIM_JOURNAL_INVALID")
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError:
            raise RecipeWorkerError("CLAIM_JOURNAL_UNAVAILABLE") from None
        if len(raw) > 512:
            raise RecipeWorkerError("CLAIM_JOURNAL_INVALID")
        try:
            record = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise RecipeWorkerError("CLAIM_JOURNAL_INVALID") from None
        request_id = record.get("request_id") if isinstance(record, dict) else None
        if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
            raise RecipeWorkerError("CLAIM_JOURNAL_INVALID")
        return request_id

    def save(self, request_id: str) -> None:
        """Durably replace the journal with one validated claim request ID."""
        if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
            raise RecipeWorkerError("CLAIM_REQUEST_ID_INVALID")
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise RecipeWorkerError("CLAIM_JOURNAL_INVALID")
        raw = (f'{{"request_id":"{request_id}"}}\n').encode("ascii")
        temporary = self.path.with_name(self.path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with temporary.open("xb") as stream:
                if os.name == "posix":
                    os.chmod(temporary, 0o600)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            if os.name == "posix":
                os.chmod(self.path, 0o600)
                descriptor = os.open(self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise RecipeWorkerError("CLAIM_JOURNAL_WRITE_FAILED") from None

    def clear(self) -> None:
        """Remove the claim request ID after the loop resolves that claim."""
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise RecipeWorkerError("CLAIM_JOURNAL_INVALID")
        try:
            self.path.unlink(missing_ok=True)
            if os.name == "posix" and self.path.parent.exists():
                descriptor = os.open(self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        except OSError:
            raise RecipeWorkerError("CLAIM_JOURNAL_WRITE_FAILED") from None


class S08Readiness:
    """Read-only dependency checks; never claim work or write health probes."""

    def __init__(self, client):
        self.client = client
        self.ready = False

    def refresh(self) -> bool:
        """Refresh readiness from read-only dependency inspections; return its state."""
        try:
            state = self.client.post(
                "state.inspect_command", {"command_id": _HEALTH_STATE_COMMAND_ID}
            )
            jobs = self.client.post("jobs.inspect", {"by": "job_id", "job_id": _HEALTH_JOB_ID})
        except Exception:
            self.ready = False
            return False
        self.ready = state.get("state") == "missing" and jobs.get("state") == "missing"
        return self.ready


class S08HealthServer:
    """Loopback-only liveness/readiness endpoints for Docker health checks."""

    def __init__(self, readiness, *, port: int = 8099):
        self.readiness = readiness
        self.server = self._server(port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def _server(self, port: int) -> ThreadingHTTPServer:
        readiness = self.readiness

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/health/live":
                    status, body = 200, b"live\n"
                elif self.path == "/health/ready":
                    status, body = (200, b"ready\n") if readiness.ready else (503, b"not-ready\n")
                else:
                    status, body = 404, b"not-found\n"
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        server.daemon_threads = True
        return server

    def start(self) -> None:
        """Start the loopback health HTTP server thread."""
        self.thread.start()

    def close(self) -> None:
        """Stop and close the health server, then wait briefly for its thread."""
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def _healthcheck() -> int:
    try:
        with urlopen("http://127.0.0.1:8099/health/ready", timeout=2) as response:
            return 0 if response.status == 200 else 1
    except Exception:
        return 1


def _read_secret(path_value: str) -> str:
    try:
        value = Path(path_value).read_text(encoding="utf-8").strip()
    except OSError:
        raise RecipeWorkerError("WORKER_SECRET_UNAVAILABLE") from None
    if not value or any(character.isspace() for character in value):
        raise RecipeWorkerError("WORKER_SECRET_INVALID")
    return value


def _reject_local_signing(_payload: bytes) -> bytes:
    raise RecipeWorkerError("LOCAL_ASSET_SIGNING_NOT_CONFIGURED")


def build_runner_from_environment() -> tuple[RecipeNormalizerRunner, ReceptHTTPClient]:
    """Build S08 clients from pinned service URLs and file-backed credentials.

    Returns the runner and shared HTTP client; configuration and credential
    errors propagate to the caller.
    """
    worker_id = os.environ.get("S08_WORKER_ID", "recipe-normalizer-1")
    lease_seconds = int(os.environ.get("S08_LEASE_SECONDS", "60"))
    token = _read_secret(os.environ["RECEPT_TOKEN_FILE"])
    key_path = Path(os.environ["C05_PIN_PUBLIC_KEY_FILE"])
    try:
        public_key = serialization.load_pem_public_key(key_path.read_bytes())
    except (OSError, ValueError):
        raise RecipeWorkerError("C05_PIN_PUBLIC_KEY_INVALID") from None
    if not isinstance(public_key, Ed25519PublicKey):
        raise RecipeWorkerError("C05_PIN_PUBLIC_KEY_INVALID")

    client = ReceptHTTPClient(
        role="S08",
        services=recept_services_from_environment(os.environ),
        tokens={"normalizer": token},
    )
    adapter = C05RecipeRulesAdapter(
        ReceptAssetStore(client),
        principal=_PRINCIPAL,
        # ReceptAssetStore delegates pin issuance to S06. The callback is
        # intentionally unusable if the runtime is accidentally switched to a
        # local store that would require a private signing key.
        signer=_reject_local_signing,
        verifier=public_key.verify,
        key_id=os.environ["C05_PIN_KEY_ID"],
    )
    worker = RecipeNormalizerWorker(
        state_jobs_client=client, rules_adapter=adapter, worker_id=worker_id
    )
    return (
        RecipeNormalizerRunner(
            client=client,
            worker=worker,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            journal=ClaimRequestJournal(
                os.environ.get("S08_CLAIM_JOURNAL", "/var/lib/s08/claim.json")
            ),
        ),
        client,
    )


def main() -> int:
    if sys.argv[1:] == ["--healthcheck"]:
        return _healthcheck()
    runner, client = build_runner_from_environment()
    stop = threading.Event()
    readiness = S08Readiness(client)
    health_server = S08HealthServer(readiness)
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    health_server.start()
    try:
        runner.run_forever(stop, readiness=readiness)
    finally:
        health_server.close()
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
