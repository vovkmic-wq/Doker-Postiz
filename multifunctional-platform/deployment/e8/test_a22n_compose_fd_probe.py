import json
from pathlib import Path
import socket
import threading
import time
from urllib.parse import parse_qs, urlsplit

import pytest

import a22n_compose_fd_probe as probe


@pytest.mark.parametrize("deadline_offset", [0.18, None], ids=["caller-deadline", "default-timeout"])
def test_docker_read_deadline_interrupts_slow_dribble_response(monkeypatch, deadline_offset):
    client, server = socket.socketpair()
    peer = {"socket_peer_pid": 1, "socket_peer_uid": 0, "socket_peer_gid": 0}
    connections = []

    class Connection:
        closed = False

        def __enter__(self):
            connections.append(self)
            return self

        def __exit__(self, *_args):
            self.closed = True
            client.close()

        def settimeout(self, value):
            client.settimeout(value)

        def connect(self, _address):
            pass

        def getsockopt(self, _level, _option, _size):
            return probe.struct.pack("3i", peer["socket_peer_pid"], peer["socket_peer_uid"], peer["socket_peer_gid"])

        def sendall(self, value):
            client.sendall(value)

        def makefile(self, *args, **kwargs):
            return client.makefile(*args, **kwargs)

        def shutdown(self, how):
            client.shutdown(how)

    body = b'{"ID":"slow-dribble"}' + (b" " * 80)
    server_errors = []

    def serve_slowly():
        try:
            server.recv(4096)
            server.sendall(f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode())
            for byte in body:
                server.sendall(bytes((byte,)))
                time.sleep(0.025)
        except OSError as exc:
            server_errors.append(exc)
        finally:
            server.close()

    worker = threading.Thread(target=serve_slowly, daemon=True)
    worker.start()
    monkeypatch.setattr(probe.socket, "AF_UNIX", getattr(socket, "AF_UNIX", socket.AF_INET), raising=False)
    monkeypatch.setattr(probe.socket, "SO_PEERCRED", getattr(socket, "SO_PEERCRED", 17), raising=False)
    monkeypatch.setattr(probe.socket, "socket", lambda *_args: Connection())
    deadline = None if deadline_offset is None else time.monotonic() + deadline_offset
    started = time.monotonic()
    try:
        with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED"):
            probe._read_docker_json(19, "/info", expected_peer=peer, timeout=1.0, deadline=deadline)
        elapsed = time.monotonic() - started
        if deadline_offset is None:
            assert 0.75 <= elapsed < 1.6
        else:
            assert 0.12 <= elapsed < 0.75
    finally:
        client.close()
        server.close()
        worker.join(timeout=1.0)
    assert not worker.is_alive()
    assert connections and connections[0].closed


@pytest.mark.parametrize("timeout", [
    pytest.param(float("nan"), id="nan"),
    pytest.param(float("inf"), id="inf"),
    pytest.param(float("-inf"), id="negative-inf"),
    pytest.param(0, id="zero"),
    pytest.param(-1, id="negative"),
    pytest.param(61, id="over-limit"),
    pytest.param(10**1000, id="integer-overflow"),
])
def test_docker_read_rejects_invalid_timeout_before_opening_socket(monkeypatch, timeout):
    monkeypatch.setattr(
        probe.socket, "socket", lambda *_args: pytest.fail("socket must not open for invalid timeout"),
    )
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_READ_TIMEOUT_INVALID"):
        probe._read_docker_json(19, "/info", timeout=timeout)


@pytest.mark.parametrize("deadline,error_code", [
    pytest.param(float("nan"), "A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID", id="nan"),
    pytest.param(float("inf"), "A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID", id="inf"),
    pytest.param(float("-inf"), "A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID", id="negative-inf"),
    pytest.param(1e308, "A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID", id="over-limit"),
    pytest.param(10**1000, "A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID", id="integer-overflow"),
    pytest.param(0, "A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED", id="expired"),
])
def test_docker_read_rejects_invalid_deadline_before_opening_socket(monkeypatch, deadline, error_code):
    monkeypatch.setattr(
        probe.socket, "socket", lambda *_args: pytest.fail("socket must not open for invalid deadline"),
    )
    with pytest.raises(probe.ComposeFDProbeError, match=error_code):
        probe._read_docker_json(19, "/info", deadline=deadline)


def test_docker_connect_timeout_has_stable_error_code(monkeypatch):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def settimeout(self, _seconds):
            pass

        def connect(self, _address):
            raise TimeoutError("synthetic connect timeout")

    monkeypatch.setattr(probe.socket, "socket", lambda *_args: Connection())
    monkeypatch.setattr(probe.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(probe.socket, "SOCK_STREAM", 1, raising=False)
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_READ_TIMEOUT"):
        probe._read_docker_json(19, "/info")


def test_docker_socket_creation_error_has_stable_error_code(monkeypatch):
    def fail_socket(*_args):
        raise OSError("synthetic descriptor exhaustion")

    monkeypatch.setattr(probe.socket, "socket", fail_socket)
    monkeypatch.setattr(probe.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(probe.socket, "SOCK_STREAM", 1, raising=False)
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_READ_INVALID"):
        probe._read_docker_json(19, "/info")


def test_docker_socket_setup_error_closes_socket_and_has_stable_error(monkeypatch):
    class Connection:
        closed = False

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.closed = True

        def settimeout(self, _seconds):
            raise OSError("synthetic socket setup error")

    connection = Connection()
    monkeypatch.setattr(probe.socket, "socket", lambda *_args: connection)
    monkeypatch.setattr(probe.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(probe.socket, "SOCK_STREAM", 1, raising=False)
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_READ_INVALID"):
        probe._read_docker_json(19, "/info")
    assert connection.closed


@pytest.mark.parametrize("foreign", [False, True])
def test_project_inventory_includes_stopped_and_rejects_foreign_labels(monkeypatch, foreign):
    def request(descriptor, endpoint, **_kwargs):
        assert descriptor == 19
        url = urlsplit(endpoint)
        assert url.path == "/containers/json"
        query = parse_qs(url.query)
        assert query["all"] == ["1"]
        assert json.loads(query["filters"][0]) == {"label": ["com.docker.compose.project=synthetic"]}
        return [{"Id": "a" * 64, "State": "created",
                 "Labels": {"com.docker.compose.project": "other" if foreign else "synthetic"}}], {}

    monkeypatch.setattr(probe, "_read_docker_json", request)
    if foreign:
        with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_PROJECT_INVENTORY_INVALID"):
            probe.read_project_container_ids(19, "synthetic")
    else:
        assert probe.read_project_container_ids(19, "synthetic") == ["a" * 64]


@pytest.mark.parametrize("changed", [False, True])
def test_project_state_read_excludes_environment_and_detects_inventory_change(monkeypatch, changed):
    container_id, image = "a" * 64, "sha256:" + "b" * 64
    expected_peer = {"socket_peer_pid": 17, "socket_peer_uid": 10001, "socket_peer_gid": 10001}
    reads = iter(([container_id], [] if changed else [container_id]))
    deadlines = []

    def read_ids(*_args, expected_peer=None, deadline=None, **_kwargs):
        deadlines.append(("ids", expected_peer, deadline))
        return next(reads)

    monkeypatch.setattr(probe, "read_project_container_ids", read_ids)

    def request(descriptor, endpoint, *, expected_peer=None, deadline=None, **_kwargs):
        deadlines.append(("detail", expected_peer, deadline))
        assert descriptor == 19 and endpoint == f"/containers/{container_id}/json"
        return {
            "Id": container_id, "Image": image, "State": {"Status": "created", "Running": False},
            "Config": {"Labels": {"com.docker.compose.project": "synthetic", "com.docker.compose.service": "probe"},
                       "Env": ["TOKEN=synthetic-test-secret"]},
        }, {}

    monkeypatch.setattr(probe, "_read_docker_json", request)
    if changed:
        with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_PROJECT_INVENTORY_CHANGED"):
            probe.read_project_container_states(19, "synthetic", expected_peer=expected_peer)
    else:
        assert probe.read_project_container_states(19, "synthetic", expected_peer=expected_peer) == [{
            "id": container_id, "service": "probe", "project_name": "synthetic",
            "state": "created", "running": False, "image_id": image,
        }]
        assert [kind for kind, _peer, _deadline in deadlines] == ["ids", "detail", "ids"]
    assert all(peer == expected_peer for _kind, peer, _deadline in deadlines)
    assert len({deadline for _kind, _peer, deadline in deadlines}) == 1
    assert deadlines[0][2] > time.monotonic()
    assert deadlines[0][2] - time.monotonic() > probe.MAX_DOCKER_TIMEOUT_SECONDS
    assert deadlines[0][2] - time.monotonic() <= probe.MAX_DOCKER_INVENTORY_SECONDS


def test_project_state_rejects_expired_shared_deadline_before_socket_open(monkeypatch):
    monkeypatch.setattr(
        probe.socket, "socket", lambda *_args: pytest.fail("expired budget must not open Docker socket"),
    )
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED"):
        probe.read_project_container_states(19, "synthetic", deadline=time.monotonic() - 0.01)


def test_synthetic_project_final_read_binds_peer_from_held_identity(monkeypatch):
    expected_peer = {"socket_peer_pid": 7, "socket_peer_uid": 0, "socket_peer_gid": 0}
    received = {}

    def read_ids(socket_fd, project, *, expected_peer=None, **_kwargs):
        received.update(socket_fd=socket_fd, project=project, peer=expected_peer)
        return []

    monkeypatch.setattr(probe, "read_project_container_ids", read_ids)
    identity = {"daemon_id": "synthetic", "socket_inode": 42, **expected_peer}
    assert probe._read_project_container_ids_for_identity(19, "synthetic", identity) == []
    assert received == {"socket_fd": 19, "project": "synthetic", "peer": expected_peer}


@pytest.mark.parametrize("observed_name", ["audit_control", "audit_control-other"])
def test_network_read_requires_exact_name(monkeypatch, observed_name):
    def request(descriptor, endpoint, **_kwargs):
        assert descriptor == 19 and endpoint == "/networks/audit_control"
        return {
            "Id": "a" * 64, "Name": observed_name, "Driver": "bridge", "Internal": True,
            "IPAM": {"Config": [{"Subnet": "172.20.0.0/24"}]}, "Labels": {"owner": "audit"},
        }, {}

    monkeypatch.setattr(probe, "_read_docker_json", request)
    if observed_name != "audit_control":
        with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_NETWORK_INVALID"):
            probe.read_docker_network(19, "control", "audit_control")
    else:
        assert probe.read_docker_network(19, "control", "audit_control") == {
            "key": "control", "id": "a" * 64, "name": "audit_control", "driver": "bridge",
            "internal": True, "ipam_subnets": ["172.20.0.0/24"], "labels": {"owner": "audit"},
        }


@pytest.mark.parametrize("privileged", [False, 0])
def test_container_security_rejects_non_boolean_privileged_flag(privileged):
    detail = {
        "Config": {"User": "10001:10001"},
        "HostConfig": {
            "ReadonlyRootfs": True, "Privileged": privileged, "PublishAllPorts": False,
            "CapDrop": ["ALL"], "CapAdd": None, "SecurityOpt": ["no-new-privileges"],
            "Devices": [], "DeviceRequests": None, "PidMode": "", "IpcMode": "private",
            "UTSMode": "", "CgroupnsMode": "private", "NetworkMode": "internal", "PortBindings": {},
        },
    }
    if type(privileged) is not bool:
        with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_CONTAINER_SECURITY_INVALID"):
            probe._container_security(detail)
    else:
        observed = probe._container_security(detail)
        assert observed["read_only"] is True and observed["privileged"] is False
        assert observed["has_port_bindings"] is False and observed["cap_drop"] == ["ALL"]


def test_synthetic_compose_input_is_valid_yaml_without_ambient_interpolation():
    import yaml

    value = yaml.safe_load(probe.SYNTHETIC_COMPOSE)
    assert set(value["services"]) == {"probe"}
    assert value["services"]["probe"]["image"] == probe.EXPECTED_IMAGE
    assert b"${" not in probe.SYNTHETIC_COMPOSE


def test_compose_config_command_uses_only_proc_fd_and_non_effectful_config():
    command = probe._config_command(
        Path("/usr/local/bin/docker-compose"), "synthetic-project-dir", 19
    )
    assert command == [
        str(Path("/usr/local/bin/docker-compose")),
        "--project-name",
        "a22n-fd-probe",
        "--project-directory",
        "synthetic-project-dir",
        "--file",
        "/proc/self/fd/19",
        "config",
        "--format",
        "json",
    ]
    assert not {"create", "up", "start", "run", "pull", "build"}.intersection(command)


def test_config_validation_accepts_only_expected_synthetic_service():
    rendered = json.dumps(
        {"services": {"probe": {"image": probe.EXPECTED_IMAGE}}}
    ).encode()
    assert probe._validate_config(rendered)["services"]["probe"]["image"] == probe.EXPECTED_IMAGE

    changed = json.dumps(
        {"services": {"probe": {"image": "busybox"}}}
    ).encode()
    with pytest.raises(
        probe.ComposeFDProbeError,
        match="A22N_COMPOSE_FD_CONFIG_CONTENT_MISMATCH",
    ):
        probe._validate_config(changed)


def test_probe_refuses_non_linux_before_cli_access(monkeypatch, tmp_path):
    monkeypatch.setattr(probe.sys, "platform", "win32")
    with pytest.raises(
        probe.ComposeFDProbeError,
        match="A22N_COMPOSE_FD_LINUX_MEMFD_REQUIRED",
    ):
        probe.probe(tmp_path / "not-used")


@pytest.mark.parametrize(("kwargs", "reason"), [
    ({"target_artifacts": {}}, "A22N_COMPOSE_FD_BINDING_REQUIRED"),
    ({"signed_binding": b"signed"}, "A22N_COMPOSE_FD_BINDING_SCOPE_INVALID"),
    ({"signed_binding": b"signed", "target_artifacts": {}}, "A22N_COMPOSE_FD_BINDING_SCOPE_INVALID"),
])
def test_signed_binding_requires_vm113_news_candidate(monkeypatch, tmp_path, kwargs, reason):
    monkeypatch.setattr(probe.sys, "platform", "linux")
    monkeypatch.setattr(probe.os, "memfd_create", lambda *_args: pytest.fail("unexpected memfd"), raising=False)
    with pytest.raises(probe.ComposeFDProbeError, match=reason):
        probe.probe(tmp_path / "not-used", **kwargs)


def test_authorization_preflight_takes_compose_and_cli_from_held_inputs(monkeypatch):
    import a22n_create_authorization as authorization

    project = "a22n-vm113-news-audit"
    actual = {"project": project, "artifacts": {"merged_compose": b"stale", "compose_plugin": b"stale"}}

    def verify(raw, binding, evidence, *, runtime_identity, target_artifacts):
        assert (raw, binding) == (b"authorization", b"binding")
        assert evidence["artifacts"] == {"merged_compose": b"sealed compose", "compose_plugin": b"sealed cli"}
        assert runtime_identity == {"vmid": 113, "daemon_id": "observed"}
        assert target_artifacts == {"network_inventory": b"inventory"}
        return {"status": "vm113_create_preflight_matched_not_executable"}

    monkeypatch.setattr(authorization, "verify_vm113_create_preflight", verify)
    kwargs = dict(
        project=project, identity={"daemon_id": "observed"},
        compose=b"sealed compose", compose_cli=b"sealed cli", target_artifacts={"network_inventory": b"inventory"},
    )
    receipt = probe._verify_held_vm113_preflight(b"authorization", b"binding", actual, **kwargs)
    assert receipt["status"] == "vm113_create_preflight_matched_not_executable"
    assert actual["artifacts"]["merged_compose"] == b"stale"
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_AUTHORIZATION_SCOPE_INVALID"):
        probe._verify_held_vm113_preflight(b"authorization", b"binding", {**actual, "project": "other"}, **kwargs)


@pytest.mark.skipif(probe.sys.platform != "linux", reason="Linux executable memfd required")
def test_cli_executes_verified_bytes_after_original_inode_is_modified(monkeypatch, tmp_path):
    source = tmp_path / "compose"
    original = Path("/usr/bin/true").read_bytes()
    source.write_bytes(original)
    monkeypatch.setattr(probe, "COMPOSE_SHA256", probe.hashlib.sha256(original).hexdigest())
    with probe._sealed_compose_cli(source) as descriptor:
        source.write_bytes(Path("/usr/bin/false").read_bytes())
        with pytest.raises(OSError):
            probe.os.pwrite(descriptor, b"x", 0)
        result = probe.subprocess.run([f"/proc/self/fd/{descriptor}"], pass_fds=(descriptor,))
        assert result.returncode == 0
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_BINARY_HASH_MISMATCH"):
        with probe._sealed_compose_cli(source):
            pytest.fail("Modified executable must be rejected")


@pytest.mark.parametrize("change", [{}, {"image": "mutable:tag"}, {"ports": ["80:80"]},
                                    {"build": "."}, {"environment": {"VALUE": "${UNPINNED}"}}])
def test_read_only_candidate_accepts_only_pinned_portless_services(change):
    project = "a22n-vm113-news-audit"
    model = {
        "name": project,
        "services": {"news": {"image": "sha256:" + "a" * 64, "pull_policy": "never", **change}},
    }
    encoded = json.dumps(model).encode()
    if change:
        with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_CANDIDATE_INVALID"):
            probe._candidate_services(encoded, project)
    else:
        assert probe._candidate_services(encoded, project) == 1


@pytest.mark.parametrize(("body", "accepted", "error_code"), [
    pytest.param(b'{"ID":"test-daemon"}', True, None, id="valid-id"),
    pytest.param(b'{"ID":42}', False, "A22N_COMPOSE_FD_DAEMON_IDENTITY_INVALID", id="invalid-id"),
    pytest.param(b'{"ID":' + b"[" * 2000 + b"0" + b"]" * 2000 + b"}", False,
                 "A22N_COMPOSE_FD_DAEMON_READ_INVALID", id="nested-json"),
])
def test_daemon_identity_uses_held_socket_and_requires_string_id(monkeypatch, body, accepted, error_code):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def settimeout(self, seconds):
            assert seconds == 8

        def connect(self, address):
            assert address == "/proc/self/fd/19"

        def getsockopt(self, _level, _option, size):
            assert size == 12
            return probe.struct.pack("3i", 1, 0, 0)

        def sendall(self, request):
            assert request.startswith(b"GET /info HTTP/1.1")

    class Response:
        status = 200

        def begin(self):
            pass

        def read(self, size):
            assert size == 2 * 1024 * 1024 + 1
            return body

    monkeypatch.setattr(probe.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(probe.socket, "SO_PEERCRED", 17, raising=False)
    monkeypatch.setattr(probe.socket, "socket", lambda *_args: Connection())
    monkeypatch.setattr(probe.http.client, "HTTPResponse", lambda _connection: Response())
    if error_code:
        with pytest.raises(probe.ComposeFDProbeError, match=error_code):
            probe._daemon_identity(19)
        return
    assert accepted
    assert probe._daemon_identity(19) == {
        "daemon_id": "test-daemon",
        "socket_peer_pid": 1,
        "socket_peer_uid": 0,
        "socket_peer_gid": 0,
    }


def test_socket_peer_identity_extracts_exact_peer_tuple_from_held_identity():
    identity = {
        "daemon_id": "test-daemon", "socket_peer_pid": 7,
        "socket_peer_uid": 10001, "socket_peer_gid": 10001,
        "socket_inode": 42,
    }
    assert probe._socket_peer_identity(identity) == {
        "socket_peer_pid": 7, "socket_peer_uid": 10001, "socket_peer_gid": 10001,
    }


@pytest.mark.parametrize("identity", [
    {},
    {"socket_peer_pid": 0, "socket_peer_uid": 0, "socket_peer_gid": 0},
    {"socket_peer_pid": True, "socket_peer_uid": 0, "socket_peer_gid": 0},
])
def test_socket_peer_identity_rejects_missing_or_invalid_values(identity):
    with pytest.raises(probe.ComposeFDProbeError, match="A22N_COMPOSE_FD_DAEMON_PEER_INVALID"):
        probe._socket_peer_identity(identity)


@pytest.mark.parametrize(("change", "error"), [
    (None, None),
    ("peer", "A22N_COMPOSE_FD_DAEMON_PEER_CHANGED"),
    ("daemon", "A22N_COMPOSE_FD_DAEMON_IDENTITY_CHANGED"),
    ("network_id", "A22N_COMPOSE_FD_NETWORK_FACTS_CHANGED"),
    ("endpoint", "A22N_COMPOSE_FD_NETWORK_FACTS_CHANGED"),
    ("network_name", "A22N_COMPOSE_FD_NETWORK_INVALID"),
    ("owner_label_missing", "A22N_COMPOSE_FD_CONTROL_NETWORK_OWNER_MISMATCH"),
    ("owner_label_wrong", "A22N_COMPOSE_FD_CONTROL_NETWORK_OWNER_MISMATCH"),
    ("network_label_missing", "A22N_COMPOSE_FD_CONTROL_NETWORK_OWNER_MISMATCH"),
    ("network_label_wrong", "A22N_COMPOSE_FD_CONTROL_NETWORK_OWNER_MISMATCH"),
    ("duplicate_json", "A22N_COMPOSE_FD_DAEMON_READ_INVALID"),
])
def test_held_network_facts_request_only_gets_and_reject_identity_changes(monkeypatch, change, error):
    peer = {"socket_peer_pid": 7, "socket_peer_uid": 0, "socket_peer_gid": 0}
    owner_project, news_project = "a22n-vm113-control-audit", "a22n-vm113-news-audit"
    network_name = "a22n_control"
    expected_requests = ["/info", f"/networks/{network_name}", "/containers/json", "/containers/json",
                         f"/networks/{network_name}", "/containers/json", "/containers/json", "/info"]
    opened, sent = [], []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def settimeout(self, seconds):
            assert seconds == 8

        def connect(self, address):
            assert address == "/proc/self/fd/19"
            self.index = len(opened)
            opened.append(address)

        def getsockopt(self, _level, _option, size):
            assert size == 12
            return probe.struct.pack("3i", 8 if change == "peer" and self.index == 2 else 7, 0, 0)

        def sendall(self, request):
            method, endpoint, version = request.decode("ascii").split("\r\n")[0].split()
            assert method == "GET" and version == "HTTP/1.1"
            parsed = urlsplit(endpoint)
            assert parsed.path == expected_requests[self.index]
            sent.append(parsed.path)
            if parsed.path == "/info":
                value = {"ID": "daemon-changed" if change == "daemon" and self.index == 7 else "daemon"}
            elif parsed.path.startswith("/networks/"):
                labels = {
                    "com.docker.compose.project": owner_project,
                    "com.docker.compose.network": "control",
                    "unrelated": "omit-me",
                }
                for case, key in (("owner", "project"), ("network", "network")):
                    if change == f"{case}_label_missing":
                        del labels[f"com.docker.compose.{key}"]
                    if change == f"{case}_label_wrong":
                        labels[f"com.docker.compose.{key}"] = "different"
                value = {
                    "Id": ("d" if change == "network_id" and self.index == 4 else "a") * 64,
                    "Name": "different" if change == "network_name" else network_name,
                    "Driver": "bridge", "Internal": True,
                    "IPAM": {"Config": [{"Subnet": "172.20.0.0/24"}]},
                    "Labels": labels,
                    "Options": None, "Containers": {
                        "b" * 64: {"EndpointID": ("e" if change == "endpoint" and self.index == 4 else "c") * 64},
                    },
                }
            else:
                project = owner_project if self.index in (2, 5) else news_project
                assert parse_qs(parsed.query) == {
                    "all": ["1"], "filters": [json.dumps({"label": [f"com.docker.compose.project={project}"]})],
                }
                value = [{"Id": "b" * 64, "Labels": {"com.docker.compose.project": project}}] if project == owner_project else []
            self.body = (b'{"ID":"good","ID":"bad"}' if change == "duplicate_json" else json.dumps(value).encode())

    class Response:
        status = 200

        def __init__(self, connection):
            self.body = connection.body

        def begin(self):
            pass

        def read(self, size):
            assert size == 2 * 1024 * 1024 + 1
            return self.body

    monkeypatch.setattr(probe.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(probe.socket, "SO_PEERCRED", 17, raising=False)
    monkeypatch.setattr(probe.socket, "socket", lambda *_args: Connection())
    monkeypatch.setattr(probe.http.client, "HTTPResponse", Response)
    kwargs = {"peer": peer, "owner_project": owner_project, "news_project": news_project,
              "control_network_name": network_name}
    if error:
        with pytest.raises(probe.ComposeFDProbeError, match=error):
            probe.collect_held_docker_network_facts(19, **kwargs)
        if change == "peer":
            assert len(opened) == 3 and sent == expected_requests[:2]
        return

    facts = probe.collect_held_docker_network_facts(19, **kwargs)
    assert sent == expected_requests
    assert facts == {
        "schema": "vm113-held-docker-network-facts-v1",
        "runtime_authorized": False, "daemon": {"daemon_id": "daemon", **peer},
        "control_network": {
            "key": "control", "id": "a" * 64, "name": network_name, "driver": "bridge",
            "internal": True, "ipam_subnets": ["172.20.0.0/24"],
            "labels": {"com.docker.compose.project": owner_project, "com.docker.compose.network": "control"},
            "options": {},
            "endpoint_ids": {"b" * 64: "c" * 64},
        },
        "project_container_ids": {owner_project: ["b" * 64], news_project: []},
    }
