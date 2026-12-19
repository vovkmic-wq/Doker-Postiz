"""Verify sealed synthetic Compose input without running Docker lifecycle commands."""

import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import http.client
from ipaddress import ip_network
import json
import math
import os
from pathlib import Path
import re
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode

from strict_json import loads as strict_json_loads


EXPECTED_IMAGE = "a22n-fd-probe:synthetic"
MAX_DOCKER_TIMEOUT_SECONDS = 60.0
MAX_DOCKER_INVENTORY_SECONDS = 300.0
COMPOSE_SHA256 = "db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576"
SYNTHETIC_COMPOSE = (
    f"services:\n  probe:\n    image: {EXPECTED_IMAGE}\n    pull_policy: never\n".encode()
)


class ComposeFDProbeError(ValueError):
    pass


def _config_command(binary, project_directory, descriptor, project="a22n-fd-probe"):
    return [
        str(binary), "--project-name", project, "--project-directory",
        project_directory, "--file", f"/proc/self/fd/{descriptor}", "config", "--format", "json",
    ]


def _validate_config(raw):
    try:
        value = json.loads(raw)
        services = value["services"]
        service = services["probe"]
        if set(services) != {"probe"} or service["image"] != EXPECTED_IMAGE:
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_CONFIG_CONTENT_MISMATCH") from exc
    return value


def _read_docker_json(socket_fd: int, endpoint: str, *, expected_peer: dict | None = None,
                      timeout: float = 8, deadline: float | None = None):
    """Issue a bounded Docker read, interrupting slow responses at deadline."""
    if type(timeout) not in (int, float):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_TIMEOUT_INVALID")
    try:
        timeout_value = float(timeout)
    except OverflowError as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_TIMEOUT_INVALID") from exc
    if not math.isfinite(timeout_value) or not 0 < timeout_value <= MAX_DOCKER_TIMEOUT_SECONDS:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_TIMEOUT_INVALID")
    now = time.monotonic()
    deadline_value = now + timeout_value if deadline is None else None
    if deadline is not None:
        if type(deadline) not in (int, float):
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID")
        try:
            deadline_value = float(deadline)
        except OverflowError as exc:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID") from exc
        if not math.isfinite(deadline_value):
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID")
        remaining = deadline_value - now
        if remaining <= 0:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED")
        if remaining > MAX_DOCKER_INVENTORY_SECONDS:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_INVALID")
        deadline_value = min(deadline_value, now + timeout_value)
    try:
        connection_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    except OSError as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_INVALID") from exc
    with connection_socket as connection:
        try:
            operation_timeout = timeout_value if deadline_value is None else min(
                timeout_value, deadline_value - time.monotonic(),
            )
            if operation_timeout <= 0:
                raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED")
            connection.settimeout(operation_timeout)
            connection.connect(f"/proc/self/fd/{socket_fd}")
            peer_format = "3i"
            peer = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize(peer_format))
            pid, uid, gid = struct.unpack(peer_format, peer)
            identity = {"socket_peer_pid": pid, "socket_peer_uid": uid, "socket_peer_gid": gid}
        except OSError as exc:
            if deadline_value is not None and time.monotonic() >= deadline_value:
                raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED") from exc
            code = (
                "A22N_COMPOSE_FD_DAEMON_READ_TIMEOUT"
                if isinstance(exc, TimeoutError)
                else "A22N_COMPOSE_FD_DAEMON_READ_INVALID"
            )
            raise ComposeFDProbeError(code) from exc
        if expected_peer is not None and identity != expected_peer:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_PEER_CHANGED")
        expired = threading.Event()
        timer = None
        if deadline_value is not None:
            def interrupt_read():
                expired.set()
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

            timer = threading.Timer(max(0.0, deadline_value - time.monotonic()), interrupt_read)
            timer.daemon = True
            timer.start()
        try:
            connection.sendall(f"GET {endpoint} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode("ascii"))
            response = http.client.HTTPResponse(connection)
            response.begin()
            raw = response.read(2 * 1024 * 1024 + 1)
            if response.status != 200 or len(raw) > 2 * 1024 * 1024:
                raise ValueError
            result = strict_json_loads(raw)
            if expired.is_set() or (deadline_value is not None and time.monotonic() >= deadline_value):
                raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED")
        except ComposeFDProbeError:
            raise
        except (http.client.HTTPException, OSError, RecursionError, ValueError) as exc:
            if expired.is_set() or (deadline_value is not None and time.monotonic() >= deadline_value):
                raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED") from exc
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_INVALID") from exc
        finally:
            if timer is not None:
                timer.cancel()
                timer.join(timeout=min(0.1, max(0.0, deadline_value - time.monotonic())))
                if timer.is_alive() or expired.is_set() or time.monotonic() >= deadline_value:
                    raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED")
    return result, identity


def _read_docker_observation(socket_fd, endpoint, expected_peer, timeout=8, deadline=None):
    kwargs = {"timeout": timeout}
    if deadline is not None:
        kwargs["deadline"] = deadline
    if expected_peer is not None:
        kwargs["expected_peer"] = expected_peer
    return _read_docker_json(socket_fd, endpoint, **kwargs)


def _daemon_identity(socket_fd, *, expected_peer: dict | None = None, timeout: float = 8,
                     deadline: float | None = None):
    """Read daemon identity through the same held socket inode Compose receives."""
    data, peer = _read_docker_observation(
        socket_fd, "/info", expected_peer, timeout=timeout, deadline=deadline,
    )
    daemon_id = data.get("ID") if isinstance(data, dict) else None
    if not isinstance(daemon_id, str) or not daemon_id or len(daemon_id) > 128:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_IDENTITY_INVALID")
    return {"daemon_id": daemon_id, **peer}


def _socket_peer_identity(identity: dict) -> dict:
    """Extract the peer tuple required to bind later reads to the held socket."""
    keys = ("socket_peer_pid", "socket_peer_uid", "socket_peer_gid")
    try:
        peer = {key: identity[key] for key in keys}
    except (KeyError, TypeError) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_PEER_INVALID") from exc
    if any(type(value) is not int or value < 0 for value in peer.values()) or peer["socket_peer_pid"] == 0:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_PEER_INVALID")
    return peer


def _read_project_container_ids_for_identity(socket_fd: int, project: str, identity: dict) -> list[str]:
    """Keep the final project read bound to the peer observed on the held socket."""
    return read_project_container_ids(
        socket_fd, project, expected_peer=_socket_peer_identity(identity),
    )


def read_project_container_ids(
    socket_fd: int,
    project: str,
    *,
    expected_peer: dict | None = None,
    timeout: float = 8,
    deadline: float | None = None,
) -> list[str]:
    """Read all container IDs in the exact Compose project, including stopped ones."""
    if deadline is None:
        deadline = time.monotonic() + timeout
    key = "com.docker.compose.project"
    query = urlencode({"all": "1", "filters": json.dumps({"label": [f"{key}={project}"]})})
    rows, _peer = _read_docker_observation(
        socket_fd, f"/containers/json?{query}", expected_peer, timeout=timeout, deadline=deadline,
    )
    if not isinstance(rows, list) or len(rows) > 256:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_PROJECT_INVENTORY_INVALID")
    ids = set()
    for row in rows:
        labels = row.get("Labels") if isinstance(row, dict) else None
        container = row.get("Id") if isinstance(row, dict) else None
        if (not isinstance(labels, dict) or labels.get(key) != project or not isinstance(container, str)
                or re.fullmatch(r"[a-f0-9]{64}", container) is None or container in ids):
            raise ComposeFDProbeError("A22N_COMPOSE_FD_PROJECT_INVENTORY_INVALID")
        ids.add(container)
    return sorted(ids)


def read_project_container_states(
    socket_fd: int,
    project: str,
    *,
    include_security: bool = False,
    expected_peer: dict | None = None,
    timeout: float = 8,
    deadline: float | None = None,
) -> list[dict]:
    """Project only non-secret container state and image facts from Docker inspect."""
    if deadline is None:
        deadline = time.monotonic() + MAX_DOCKER_INVENTORY_SECONDS
    ids = read_project_container_ids(
        socket_fd, project, expected_peer=expected_peer, timeout=timeout, deadline=deadline,
    )
    services = set()
    containers = []
    for container_id in ids:
        detail, _peer = _read_docker_json(
            socket_fd, f"/containers/{container_id}/json", expected_peer=expected_peer,
            timeout=timeout, deadline=deadline,
        )
        try:
            labels = detail["Config"]["Labels"]
            state = detail["State"]
            service = labels["com.docker.compose.service"]
            image = detail["Image"]
            if (
                detail["Id"] != container_id or labels["com.docker.compose.project"] != project
                or not isinstance(service, str) or not service or service in services
                or not isinstance(image, str) or re.fullmatch(r"sha256:[a-f0-9]{64}", image) is None
                or not isinstance(state["Status"], str) or not state["Status"]
                or type(state["Running"]) is not bool
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError) as exc:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_CONTAINER_STATE_INVALID") from exc
        services.add(service)
        observation = {
            "id": container_id, "service": service, "project_name": project,
            "state": state["Status"], "running": state["Running"], "image_id": image,
        }
        if include_security:
            observation["security"] = _container_security(detail)
        containers.append(observation)
    if read_project_container_ids(
        socket_fd, project, expected_peer=expected_peer, timeout=timeout, deadline=deadline,
    ) != ids:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_PROJECT_INVENTORY_CHANGED")
    return containers


def _container_security(detail: dict) -> dict:
    """Keep observable controls separate from Compose-only policy fields."""
    try:
        host = detail["HostConfig"]
        result = {
            "user": detail["Config"]["User"],
            "read_only": host["ReadonlyRootfs"],
            "privileged": host["Privileged"],
            "cap_drop": host["CapDrop"] or [],
            "cap_add": host["CapAdd"] or [],
            "security_opt": host["SecurityOpt"] or [],
            "devices": host["Devices"] or [],
            "device_requests": host.get("DeviceRequests") or [],
            "pid_mode": host["PidMode"],
            "ipc_mode": host["IpcMode"],
            "uts_mode": host["UTSMode"],
            "cgroup_mode": host["CgroupnsMode"],
            "network_mode": host["NetworkMode"],
            "has_port_bindings": bool(host["PortBindings"] or host["PublishAllPorts"]),
        }
        if (
            any(type(host[key]) is not bool for key in ("ReadonlyRootfs", "Privileged", "PublishAllPorts"))
            or any(not isinstance(result[key], str) for key in (
                "user", "pid_mode", "ipc_mode", "uts_mode", "cgroup_mode", "network_mode",
            ))
            or any(not isinstance(result[key], list) for key in (
                "cap_drop", "cap_add", "security_opt", "devices", "device_requests",
            ))
            or (host["PortBindings"] is not None and not isinstance(host["PortBindings"], dict))
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_CONTAINER_SECURITY_INVALID") from exc
    return result


def read_docker_network(socket_fd: int, key: str, name: str, *, expected_peer: dict | None = None,
                        include_membership: bool = False, timeout: float = 8,
                        deadline: float | None = None) -> dict:
    """Read the exact network identified by its canonical Docker name."""
    if not isinstance(name, str) or re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name) is None:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_NETWORK_INVALID")
    network, _peer = _read_docker_observation(
        socket_fd, f"/networks/{name}", expected_peer, timeout=timeout, deadline=deadline,
    )
    try:
        network_id = network["Id"]
        rows = network["IPAM"]["Config"] or []
        subnets = [row["Subnet"] for row in rows]
        if (
            network["Name"] != name or not isinstance(network_id, str)
            or re.fullmatch(r"[a-f0-9]{64}", network_id) is None
            or not isinstance(network["Driver"], str) or type(network["Internal"]) is not bool
            or not isinstance(network["Labels"], dict)
            or any(not isinstance(value, str) or not value for value in subnets)
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_NETWORK_INVALID") from exc
    result = {
        "key": key, "id": network_id, "name": name, "driver": network["Driver"],
        "internal": network["Internal"], "ipam_subnets": subnets, "labels": network["Labels"],
    }
    if include_membership:
        result.update(_network_membership(network, subnets))
    return result


def _network_membership(network: dict, subnets: list[str]) -> dict:
    """Project stable network membership without returning arbitrary Docker metadata."""
    try:
        options = network["Options"] if network["Options"] is not None else {}
        containers = network["Containers"] if network["Containers"] is not None else {}
        if (not isinstance(options, dict) or not isinstance(containers, dict) or len(containers) > 256
                or any(not isinstance(value, str) for value in options.values())):
            raise ValueError
        canonical_subnets = sorted(str(ip_network(subnet)) for subnet in subnets)
        if len(set(canonical_subnets)) != len(canonical_subnets):
            raise ValueError
        endpoint_ids = {}
        for container_id, endpoint in containers.items():
            endpoint_id = endpoint["EndpointID"]
            if (not re.fullmatch(r"[a-f0-9]{64}", container_id)
                    or not re.fullmatch(r"[a-f0-9]{64}", endpoint_id)
                    or endpoint_id in endpoint_ids.values()):
                raise ValueError
            endpoint_ids[container_id] = endpoint_id
        labels = {key: value for key, value in network["Labels"].items()
                  if key in {"com.docker.compose.project", "com.docker.compose.network"}}
        if any(not isinstance(value, str) or not value for value in labels.values()):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_NETWORK_INVALID") from exc
    return {
        "labels": labels, "ipam_subnets": canonical_subnets, "options": options,
        "endpoint_ids": dict(sorted(endpoint_ids.items())),
    }


def collect_held_docker_network_facts(
    socket_fd: int, *, peer: dict, owner_project: str, news_project: str, control_network_name: str,
) -> dict:
    """Read twice from an already-held peer without granting runtime authorization."""
    peer_keys = {"socket_peer_pid", "socket_peer_uid", "socket_peer_gid"}
    if (not isinstance(peer, dict) or peer.keys() != peer_keys
            or any(type(value) is not int or value < 0 for value in peer.values())
            or peer["socket_peer_pid"] == 0):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_PEER_INVALID")
    projects = (owner_project, news_project)
    if (any(not isinstance(project, str) or re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", project) is None
            for project in projects) or owner_project == news_project):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_PROJECT_INVENTORY_INVALID")

    def observe():
        control_network = read_docker_network(
            socket_fd, "control", control_network_name, expected_peer=peer, include_membership=True,
        )
        labels = control_network["labels"]
        if (labels.get("com.docker.compose.project") != owner_project
                or labels.get("com.docker.compose.network") != "control"):
            raise ComposeFDProbeError("A22N_COMPOSE_FD_CONTROL_NETWORK_OWNER_MISMATCH")
        return {
            "control_network": control_network,
            "project_container_ids": {
                project: read_project_container_ids(socket_fd, project, expected_peer=peer)
                for project in projects
            },
        }

    daemon = _daemon_identity(socket_fd, expected_peer=peer)
    first = observe()
    if observe() != first:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_NETWORK_FACTS_CHANGED")
    if _daemon_identity(socket_fd, expected_peer=peer) != daemon:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_IDENTITY_CHANGED")
    return {
        "schema": "vm113-held-docker-network-facts-v1",
        "runtime_authorized": False,
        "daemon": daemon,
        **first,
    }


def _candidate_services(raw: bytes, project: str) -> int:
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= 1024 * 1024 or b"$" in raw:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_CANDIDATE_INVALID")
    try:
        model = json.loads(raw)
        services = model["services"]
        if (set(model) - {"name", "services", "networks", "volumes", "secrets", "configs"}
                or model.get("name") != project
                or not isinstance(services, dict) or not services
                or any(not re.fullmatch(r"sha256:[a-f0-9]{64}", s.get("image", ""))
                       or s.get("pull_policy") != "never"
                       or set(s) & {"build", "ports", "extends", "env_file"}
                       for s in services.values())):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_CANDIDATE_INVALID") from exc
    return len(services)


@contextmanager
def held_docker_socket(socket_path: Path, *, deadline: float | None = None):
    """Keep the observed Docker socket inode open for the entire handoff."""
    descriptor = os.open(socket_path, os.O_PATH | os.O_NOFOLLOW)
    try:
        identity = os.fstat(descriptor)
        if not stat.S_ISSOCK(identity.st_mode):
            raise ComposeFDProbeError("A22N_COMPOSE_FD_NOT_A_SOCKET")
        daemon = _daemon_identity(descriptor) if deadline is None else _daemon_identity(descriptor, deadline=deadline)
        yield descriptor, {
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip(),
            "socket_device": identity.st_dev,
            "socket_inode": identity.st_ino,
            **daemon,
        }
        final_daemon = _daemon_identity(descriptor) if deadline is None else _daemon_identity(descriptor, deadline=deadline)
        if final_daemon != daemon:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_DAEMON_IDENTITY_CHANGED")
    finally:
        os.close(descriptor)


@contextmanager
def sealed_compose_input(input_bytes: bytes):
    """Keep immutable Compose bytes available until the caller closes the handoff."""
    import fcntl

    descriptor = os.memfd_create("a22n-compose-input", os.MFD_ALLOW_SEALING)
    try:
        if os.write(descriptor, input_bytes) != len(input_bytes):
            raise ComposeFDProbeError("A22N_COMPOSE_FD_INPUT_WRITE_FAILED")
        os.lseek(descriptor, 0, os.SEEK_SET)
        seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
        fcntl.fcntl(descriptor, fcntl.F_ADD_SEALS, seals)
        if fcntl.fcntl(descriptor, fcntl.F_GET_SEALS) != seals:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_INPUT_NOT_SEALED")
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def _sealed_compose_cli(binary: Path):
    """Execute the bytes we hashed, even if the source inode is later modified."""
    import fcntl
    import shutil

    descriptor = os.memfd_create(
        "a22n-compose-cli", os.MFD_ALLOW_SEALING | getattr(os, "MFD_EXEC", 0x0010)
    )
    try:
        with binary.open("rb") as source, os.fdopen(os.dup(descriptor), "wb") as copy:
            shutil.copyfileobj(source, copy)
        os.fchmod(descriptor, 0o500)
        seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
        fcntl.fcntl(descriptor, fcntl.F_ADD_SEALS, seals)
        os.lseek(descriptor, 0, os.SEEK_SET)
        with os.fdopen(os.dup(descriptor), "rb") as immutable:
            if hashlib.file_digest(immutable, "sha256").hexdigest() != COMPOSE_SHA256:
                raise ComposeFDProbeError("A22N_COMPOSE_FD_BINARY_HASH_MISMATCH")
        yield descriptor
    finally:
        os.close(descriptor)


def _verify_held_vm113_preflight(
    signed_authorization: bytes, signed_binding: bytes, actual: dict, *,
    project: str, identity: dict, compose: bytes, compose_cli: bytes, target_artifacts: dict[str, bytes],
) -> dict:
    from a22n_create_authorization import verify_vm113_create_preflight

    if not isinstance(actual, dict) or actual.get("project") != project or not isinstance(actual.get("artifacts"), dict):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_AUTHORIZATION_SCOPE_INVALID")
    evidence = {**actual, "artifacts": {
        **actual["artifacts"], "merged_compose": compose, "compose_plugin": compose_cli,
    }}
    return verify_vm113_create_preflight(
        signed_authorization, signed_binding, evidence,
        runtime_identity={"vmid": 113, **identity}, target_artifacts=target_artifacts,
    )


def probe(binary: Path, *, socket_path: Path | None = None,
          candidate_compose: bytes | None = None, project: str = "a22n-fd-probe",
          signed_binding: bytes | None = None,
          target_artifacts: dict[str, bytes] | None = None,
          signed_authorization: bytes | None = None, actual_authorization_evidence: dict | None = None) -> dict:
    if sys.platform != "linux" or not hasattr(os, "memfd_create"):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_LINUX_MEMFD_REQUIRED")
    if signed_binding is None:
        if target_artifacts is not None:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_BINDING_REQUIRED")
    elif project != "a22n-vm113-news-audit" or candidate_compose is None or target_artifacts is None:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_BINDING_SCOPE_INVALID")
    if ((signed_authorization is None) != (actual_authorization_evidence is None)
            or (signed_authorization is not None and signed_binding is None)):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_AUTHORIZATION_SCOPE_INVALID")

    if candidate_compose is None:
        if project != "a22n-fd-probe":
            raise ComposeFDProbeError("A22N_COMPOSE_FD_CANDIDATE_SCOPE_INVALID")
        input_bytes, service_count = SYNTHETIC_COMPOSE, 1
    else:
        if socket_path is None or project not in {"a22n-vm113-control-audit", "a22n-vm113-news-audit"}:
            raise ComposeFDProbeError("A22N_COMPOSE_FD_CANDIDATE_SCOPE_INVALID")
        input_bytes, service_count = candidate_compose, _candidate_services(candidate_compose, project)

    try:
        with _sealed_compose_cli(binary) as executable_fd:
            opened_binary = Path(f"/proc/self/fd/{executable_fd}")
            socket_context = held_docker_socket(socket_path) if socket_path is not None else nullcontext((None, {}))
            with (tempfile.TemporaryDirectory(prefix="a22n-compose-fd-") as directory,
                  sealed_compose_input(input_bytes) as descriptor,
                  socket_context as (socket_fd, identity)):
                command = _config_command(opened_binary, directory, descriptor, project)
                environment = {"HOME": directory, "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
                inherited = (executable_fd, descriptor)
                action = "config"
                binding_receipt = {}
                preflight_receipt = {}
                if socket_fd is not None:
                    if signed_authorization is not None:
                        preflight_receipt = _verify_held_vm113_preflight(
                            signed_authorization, signed_binding, actual_authorization_evidence,
                            project=project, identity=identity,
                            compose=Path(f"/proc/self/fd/{descriptor}").read_bytes(),
                            compose_cli=opened_binary.read_bytes(),
                            target_artifacts=target_artifacts,
                        )
                    elif signed_binding is not None:
                        from a22n_create_authorization import verify_vm113_runtime_binding
                        binding_receipt = verify_vm113_runtime_binding(
                            signed_binding,
                            identity={"vmid": 113, **identity},
                            merged_compose=Path(f"/proc/self/fd/{descriptor}").read_bytes(),
                            compose_cli=opened_binary.read_bytes(),
                            target_artifacts=target_artifacts,
                        )
                    action = "ps"
                    command[-3:] = ["ps", "--all", "--format", "json"]
                    environment["DOCKER_HOST"] = f"unix:///proc/self/fd/{socket_fd}"
                    inherited += (socket_fd,)
                result = subprocess.run(
                    command,
                    cwd=directory,
                    env=environment,
                    pass_fds=inherited,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                if result.returncode:
                    raise ComposeFDProbeError(f"A22N_COMPOSE_FD_{action.upper()}_COMMAND_FAILED")
                if socket_fd is not None:
                    # The synthetic project must be empty. Compose emits either no
                    # output or an empty array, depending on the CLI version.
                    if (result.stdout.strip() not in (b"", b"[]")
                            or _read_project_container_ids_for_identity(socket_fd, project, identity)):
                        raise ComposeFDProbeError("A22N_COMPOSE_FD_SYNTHETIC_PROJECT_NOT_EMPTY")
                    return {
                        "status": "pass",
                        "command_class": "ps_only",
                        "compose_cli_sha256": COMPOSE_SHA256,
                        "compose_input_sha256": hashlib.sha256(input_bytes).hexdigest(),
                        "project": project,
                        "service_count": service_count,
                        "memfd_seals_verified": True,
                        **identity,
                        **({"runtime_binding": binding_receipt} if binding_receipt else {}),
                        **({"create_preflight": preflight_receipt} if preflight_receipt else {}),
                        "inherited_file_descriptor": descriptor,
                        "inherited_socket_descriptor": socket_fd,
                    }
                _validate_config(result.stdout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ComposeFDProbeError("A22N_COMPOSE_FD_PROBE_UNAVAILABLE") from exc
    return {
        "status": "pass",
        "compose_cli_sha256": COMPOSE_SHA256,
        "compose_input_sha256": hashlib.sha256(SYNTHETIC_COMPOSE).hexdigest(),
        "rendered_config_sha256": hashlib.sha256(result.stdout).hexdigest(),
        "inherited_file_descriptor": descriptor,
        "memfd_seals_verified": True,
        "command_class": "config_only",
        "daemon_endpoint_configured": False,
        "service_names": ["probe"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-binary", type=Path, required=True)
    parser.add_argument("--read-only-socket", type=Path)
    args = parser.parse_args()
    try:
        result = probe(args.compose_binary, socket_path=args.read_only_socket)
    except ComposeFDProbeError as exc:
        print(json.dumps({"status": "rejected", "reason": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
