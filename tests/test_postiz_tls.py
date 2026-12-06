"""Pinned private CA handling for the Postiz HTTPS client."""

from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID
import pytest

from max_postiz_agent.config import AgentError, validate_schema
from max_postiz_agent.postiz import PostizClient


def _ca_pem(*, is_ca=True, dns_san=None):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic Postiz test CA")])
    now = datetime.now(UTC)
    builder = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
               .serial_number(x509.random_serial_number())
               .not_valid_before((now - timedelta(minutes=1)).replace(tzinfo=None))
               .not_valid_after((now + timedelta(days=1)).replace(tzinfo=None))
               .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True))
    if dns_san:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(dns_san)]), critical=False,
        )
    cert = builder.sign(key, hashes.SHA256())
    return cert.public_bytes(Encoding.PEM)


def _capture_client(monkeypatch):
    captured = {}
    real_client = httpx.Client

    def create(**kwargs):
        captured.update(kwargs)
        return real_client(**kwargs)

    monkeypatch.setattr("max_postiz_agent.postiz.httpx.Client", create)
    return captured


def test_default_postiz_tls_keeps_system_verification_and_ambient_env_disabled(monkeypatch):
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid/api/public/v1")
    monkeypatch.setenv("POSTIZ_API_KEY", "synthetic-token")
    captured = _capture_client(monkeypatch)
    client = PostizClient({}, httpx.MockTransport(lambda _request: httpx.Response(200, json=[])))
    try:
        assert "verify" not in captured
        assert captured["trust_env"] is False
        assert captured["follow_redirects"] is False
    finally:
        client.close()


def test_postiz_api_key_can_be_loaded_from_private_file_without_direct_env(tmp_path, monkeypatch):
    secret_file = tmp_path / "postiz-api-key"
    secret_file.write_bytes(b"synthetic-file-token\n")
    secret_file.chmod(0o600)
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid/api/public/v1")
    monkeypatch.delenv("POSTIZ_API_KEY", raising=False)
    monkeypatch.setenv("POSTIZ_SECRET_FILE", str(secret_file))
    client = PostizClient({"api_key_file_env": "POSTIZ_SECRET_FILE"},
                          httpx.MockTransport(lambda _request: httpx.Response(200, json=[])))
    try:
        assert client.key == "synthetic-file-token"
    finally:
        client.close()


def test_existing_custom_direct_key_environment_name_still_works(monkeypatch):
    monkeypatch.setenv("postiz.api_key", "synthetic-direct-token")
    client = PostizClient({"api_key_env": "postiz.api_key"})
    try:
        assert client.key == "synthetic-direct-token"
    finally:
        client.close()


def test_postiz_api_key_file_rejects_ambiguous_direct_env_and_unsafe_file(tmp_path, monkeypatch):
    secret_file = tmp_path / "postiz-api-key"
    secret_file.write_bytes(b"synthetic-file-token")
    secret_file.chmod(0o600)
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid/api/public/v1")
    monkeypatch.setenv("POSTIZ_API_KEY", "direct-token")
    monkeypatch.setenv("POSTIZ_SECRET_FILE", str(secret_file))
    with pytest.raises(AgentError, match="POSTIZ_API_KEY_CONFIG_INVALID"):
        PostizClient({"api_key_file_env": "POSTIZ_SECRET_FILE"},
                     httpx.MockTransport(lambda _request: httpx.Response(200)))

    monkeypatch.delenv("POSTIZ_API_KEY")
    secret_file.chmod(0o644)
    if __import__("os").name != "nt":
        with pytest.raises(AgentError, match="POSTIZ_API_KEY_FILE_INVALID"):
            PostizClient({"api_key_file_env": "POSTIZ_SECRET_FILE"},
                         httpx.MockTransport(lambda _request: httpx.Response(200)))


def test_postiz_api_key_file_rejects_missing_nonregular_and_oversized_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid/api/public/v1")
    monkeypatch.delenv("POSTIZ_API_KEY", raising=False)
    monkeypatch.setenv("POSTIZ_SECRET_FILE", str(tmp_path / "missing"))
    options = {"api_key_file_env": "POSTIZ_SECRET_FILE"}
    with pytest.raises(AgentError, match="POSTIZ_API_KEY_FILE_INVALID"):
        PostizClient(options, httpx.MockTransport(lambda _request: httpx.Response(200)))

    folder = tmp_path / "secret-dir"
    folder.mkdir()
    monkeypatch.setenv("POSTIZ_SECRET_FILE", str(folder))
    with pytest.raises(AgentError, match="POSTIZ_API_KEY_FILE_INVALID"):
        PostizClient(options, httpx.MockTransport(lambda _request: httpx.Response(200)))

    large = tmp_path / "large-secret"
    large.write_bytes(b"x" * (16 * 1024 + 1))
    large.chmod(0o600)
    monkeypatch.setenv("POSTIZ_SECRET_FILE", str(large))
    with pytest.raises(AgentError, match="POSTIZ_API_KEY_FILE_INVALID"):
        PostizClient(options, httpx.MockTransport(lambda _request: httpx.Response(200)))


def test_postiz_api_key_file_schema_accepts_file_source():
    root = Path(__file__).resolve().parents[1]
    valid = {"schema_version": "1.0", "postiz": {"api_key_file_env": "POSTIZ_SECRET_FILE"},
             "targets": [], "tasks": []}
    validate_schema(root, "publishing.schema.json", valid)


def test_pinned_private_ca_creates_required_context_only_for_https(tmp_path, monkeypatch):
    ca_file = tmp_path / "postiz-ca.pem"
    ca_bytes = _ca_pem()
    ca_file.write_bytes(ca_bytes)
    ca_file.chmod(0o600)
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid:5443/api/public/v1")
    monkeypatch.setenv("POSTIZ_API_KEY", "synthetic-token")
    monkeypatch.setenv("POSTIZ_INTERNAL_CA_FILE", str(ca_file))
    captured = _capture_client(monkeypatch)
    client = PostizClient({"tls_ca_file_env": "POSTIZ_INTERNAL_CA_FILE",
                           "tls_ca_sha256": hashlib.sha256(ca_bytes).hexdigest()},
                          httpx.MockTransport(lambda _request: httpx.Response(200, json=[])))
    try:
        context = captured["verify"]
        assert context.verify_mode == 2  # ssl.CERT_REQUIRED
        assert context.check_hostname is True
        assert captured["trust_env"] is False
    finally:
        client.close()


def test_pinned_self_signed_leaf_requires_exact_postiz_dns_identity(tmp_path, monkeypatch):
    leaf = _ca_pem(is_ca=False, dns_san="postiz.example.invalid")
    ca_file = tmp_path / "postiz-leaf.pem"
    ca_file.write_bytes(leaf)
    ca_file.chmod(0o600)
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid:5443/api/public/v1")
    monkeypatch.setenv("POSTIZ_API_KEY", "synthetic-token")
    monkeypatch.setenv("POSTIZ_CA", str(ca_file))
    captured = _capture_client(monkeypatch)
    client = PostizClient({"tls_ca_file_env": "POSTIZ_CA",
                           "tls_ca_sha256": hashlib.sha256(leaf).hexdigest()},
                          httpx.MockTransport(lambda _request: httpx.Response(200, json=[])))
    try:
        assert captured["verify"].verify_mode == 2
        assert captured["verify"].check_hostname is True
    finally:
        client.close()

    monkeypatch.setenv("POSTIZ_BASE_URL", "https://other.example.invalid:5443/api/public/v1")
    with pytest.raises(AgentError, match="POSTIZ_TLS_CA_FILE_INVALID"):
        PostizClient({"tls_ca_file_env": "POSTIZ_CA",
                      "tls_ca_sha256": hashlib.sha256(leaf).hexdigest()},
                     httpx.MockTransport(lambda _request: httpx.Response(200)))


@pytest.mark.parametrize(("options", "base_url", "env_value", "data", "expected"), [
    ({"tls_ca_file_env": "POSTIZ_CA"}, "https://postiz.example.invalid", "/unused",
     b"unused", "POSTIZ_TLS_CA_CONFIG_INVALID"),
    ({"tls_ca_file_env": "POSTIZ_CA", "tls_ca_sha256": "0" * 64},
     "http://127.0.0.1:14007", "/unused", b"unused", "POSTIZ_TLS_CA_HTTPS_REQUIRED"),
    ({"tls_ca_file_env": "POSTIZ_CA", "tls_ca_sha256": "0" * 64},
     "https://postiz.example.invalid", "relative-ca.pem", b"unused", "POSTIZ_TLS_CA_FILE_INVALID"),
    ({"tls_ca_file_env": "POSTIZ_CA", "tls_ca_sha256": "0" * 64},
     "https://postiz.example.invalid", None, b"unused", "POSTIZ_TLS_CA_FILE_INVALID"),
])
def test_pinned_ca_rejects_incomplete_or_unsafe_configuration(
        tmp_path, monkeypatch, options, base_url, env_value, data, expected):
    monkeypatch.setenv("POSTIZ_BASE_URL", base_url)
    monkeypatch.setenv("POSTIZ_API_KEY", "synthetic-token")
    if env_value is not None:
        monkeypatch.setenv("POSTIZ_CA", env_value)
    else:
        monkeypatch.delenv("POSTIZ_CA", raising=False)
    with pytest.raises(AgentError, match=expected):
        PostizClient(options, httpx.MockTransport(lambda _request: httpx.Response(200)))


def test_pinned_ca_rejects_digest_mismatch_and_non_ca_certificate(tmp_path, monkeypatch):
    ca_file = tmp_path / "postiz-ca.pem"
    ca_file.write_bytes(_ca_pem())
    ca_file.chmod(0o600)
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid")
    monkeypatch.setenv("POSTIZ_API_KEY", "synthetic-token")
    monkeypatch.setenv("POSTIZ_CA", str(ca_file))
    options = {"tls_ca_file_env": "POSTIZ_CA", "tls_ca_sha256": "0" * 64}
    with pytest.raises(AgentError, match="POSTIZ_TLS_CA_FILE_INVALID"):
        PostizClient(options, httpx.MockTransport(lambda _request: httpx.Response(200)))
    leaf = _ca_pem(is_ca=False)
    ca_file.write_bytes(leaf)
    options["tls_ca_sha256"] = hashlib.sha256(leaf).hexdigest()
    with pytest.raises(AgentError, match="POSTIZ_TLS_CA_FILE_INVALID"):
        PostizClient(options, httpx.MockTransport(lambda _request: httpx.Response(200)))


def test_pinned_ca_rejects_symlink_component(tmp_path, monkeypatch):
    ca_file = tmp_path / "postiz-ca.pem"
    ca_bytes = _ca_pem()
    ca_file.write_bytes(ca_bytes)
    ca_file.chmod(0o600)
    monkeypatch.setenv("POSTIZ_BASE_URL", "https://postiz.example.invalid")
    monkeypatch.setenv("POSTIZ_API_KEY", "synthetic-token")
    monkeypatch.setenv("POSTIZ_CA", str(ca_file))
    original_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == ca_file or original_is_symlink(path))
    with pytest.raises(AgentError, match="POSTIZ_TLS_CA_FILE_INVALID"):
        PostizClient({"tls_ca_file_env": "POSTIZ_CA",
                      "tls_ca_sha256": hashlib.sha256(ca_bytes).hexdigest()},
                     httpx.MockTransport(lambda _request: httpx.Response(200)))


def test_publishing_schema_accepts_only_explicit_ca_env_and_sha_pair():
    root = Path(__file__).resolve().parents[1]
    valid = {"schema_version": "1.0", "postiz": {
        "tls_ca_file_env": "POSTIZ_INTERNAL_CA_FILE", "tls_ca_sha256": "a" * 64,
    }, "targets": [], "tasks": []}
    validate_schema(root, "publishing.schema.json", valid)
    invalid = json.loads(json.dumps(valid))
    invalid["postiz"]["tls_ca_sha256"] = "not-a-sha"
    with pytest.raises(AgentError, match="CONFIG_SCHEMA_INVALID"):
        validate_schema(root, "publishing.schema.json", invalid)
