"""Drive isolated E8 workloads on a real hourly schedule and retain run evidence."""

import argparse
import ast
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from uuid import UUID

from guest_capacity import container_memory, read_sample
from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan
from soak_feed import HOURS, PROFILES


class SoakError(RuntimeError):
    pass


def docker(args, timeout=60, *, stdin=None):
    try:
        result = subprocess.run(
            ["docker", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            input=stdin,
        )
    except subprocess.TimeoutExpired:
        raise SoakError("E8_COMMAND_OUTCOME_UNKNOWN") from None
    if result.returncode or not 0 < len(result.stdout) <= 1024 * 1024:
        raise SoakError("E8_COMMAND_FAILED")
    return result.stdout


def verify_container(role):
    cid, image = role["container_id"], role["image_id"]
    if not re.fullmatch("[a-f0-9]{64}", cid) or not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise SoakError("E8_RUNTIME_PIN_REQUIRED")
    view = json.loads(docker(["inspect", cid]))[0]
    if not view["State"]["Running"] or view["Image"] != image:
        raise SoakError("E8_RUNTIME_PIN_MISMATCH")
    if view["HostConfig"]["Privileged"] or view["HostConfig"]["NetworkMode"] in (
        "host",
        "bridge",
        "default",
    ):
        raise SoakError("E8_NAMESPACE_INVALID")
    guard = (
        "import importlib.metadata as m; from pathlib import Path; import max_postiz_agent as p; "
        'assert m.version("max-postiz-agent")==p.__version__=="0.15.28"; '
        'assert not any(r.split()[1]=="00000000" for r in Path("/proc/net/route").read_text().splitlines()[1:]); '
        'assert not any(r.split()[0]=="0"*32 and r.split()[1]=="00" and r.split()[-1]!="lo" '
        'for r in Path("/proc/net/ipv6_route").read_text().splitlines()); print("ok")'
    )
    docker(["exec", cid, "/opt/venv/bin/python", "-c", guard])


def verifier_hashes(profile):
    """Pin project modules imported by the independent verifier, including deferred imports."""
    directory = Path(__file__).resolve().parent
    roots = (directory, directory.parents[1] / "profiles")
    pending = [directory / ("soak_verify_" + profile.replace("-", "_") + ".py")]
    expected = {}
    while pending:
        path = pending.pop()
        if path.stem in expected:
            continue
        source = path.read_bytes()
        expected[path.stem] = hashlib.sha256(source).hexdigest()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                filename = name.partition(".")[0] + ".py"
                for root in roots:
                    candidate = root / filename
                    if candidate.is_file():
                        pending.append(candidate)
                        break
    return expected


def verify_replay_runtime(role, profile):
    expected = verifier_hashes(profile)
    # Match the search path of the actual script without executing the modules being checked.
    code = """import hashlib, importlib.util, json, pathlib, sys
sys.path[0] = '/run/e8'
actual = {}
for name in sys.argv[1:]:
    spec = importlib.util.find_spec(name)
    if spec is not None and spec.origin and spec.origin.endswith('.py'):
        actual[name] = hashlib.sha256(pathlib.Path(spec.origin).read_bytes()).hexdigest()
print(json.dumps(actual))
"""
    raw = docker(
        ["exec", role["container_id"], "/opt/venv/bin/python", "-c", code, *sorted(expected)]
    )
    if json.loads(raw) != expected:
        raise SoakError("E8_VERIFIER_CODE_MISMATCH")


def run_stage(role, argv, timeout):
    verify_container(role)
    return json.loads(docker(["exec", role["container_id"], *argv], timeout=timeout))


def resolve_args(argv, values):
    # No shell and no formatting of arbitrary command fragments.
    if not isinstance(argv, list) or not argv or any(not isinstance(s, str) or not s for s in argv):
        raise SoakError("E8_STAGE_ARGV_INVALID")
    return [values.get(s, s) for s in argv]


class Journal:
    def __init__(self, stream):
        self.stream = stream
        self.lock = threading.Lock()

    def write(self, event, **fields):
        row = {"event": event, "time_utc": datetime.now(timezone.utc).isoformat(), **fields}
        with self.lock:
            self.stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
            self.stream.flush()
            os.fsync(self.stream.fileno())


def require_volume_budget(plan, sample):
    if sample["volume_available_bytes"] < plan["min_free_volume_bytes"]:
        raise SoakError("E8_VOLUME_BYTES_BELOW_RESERVE")
    if sample["volume_available_inodes"] < plan.get("min_free_volume_inodes", 128):
        raise SoakError("E8_VOLUME_INODES_BELOW_RESERVE")


def profile_hour(
    profile,
    plan,
    hour,
    start,
    journal,
    execute=run_stage,
    quarantine=None,
    capacity_plan=None,
    *,
    news_russian=False,
):
    values = {"{hour}": str(hour), "{start}": start, "{profile}": profile}
    active = "ingestion"
    try:
        intake = execute(plan["ingestion"], resolve_args(plan["ingestion"]["argv"], values), 60)
        if intake["profile"] != profile or intake["hour"] != hour:
            raise SoakError("E8_INGESTION_SCOPE_MISMATCH")
        journal.write("ingestion", profile=profile, hour=hour, result=intake)
        if capacity_plan is not None:
            active = "volume_budget"
            require_volume_budget(capacity_plan, read_sample(capacity_plan["volume"]))
        if profile == "finance" and "fact_writer" in plan:
            active = "stage_finance_facts"
            writer = plan["fact_writer"]
            report = execute(
                writer,
                [
                    "/opt/venv/bin/python",
                    "/run/e8/seed_historical_bulletin.py",
                    "--state",
                    writer["state_dir"],
                    "--instance",
                    plan["instance_id"],
                    "--start",
                    start,
                    "--hour",
                    str(hour),
                ],
                60,
            )
            if (
                report.get("profile") != profile
                or report.get("instance_id") != plan["instance_id"]
                or report.get("hour") != hour
                or not re.fullmatch("[a-f0-9]{64}", report.get("batch_sha256", ""))
            ):
                raise SoakError("E8_FINANCE_FACT_RECEIPT_MISMATCH")
            journal.write("finance_facts_staged", hour=hour, result=report)
        active = "prepare"
        journal.write("start_prepare", profile=profile, hour=hour)
        material = execute(
            plan["prepare"], resolve_args(plan["prepare"]["argv"], values), plan["prepare_timeout"]
        )
        if (
            material["instance_id"] != plan["instance_id"]
            or material["hour"] != hour
            or material["profile"] != profile
            or material["state"] != "ready"
        ):
            raise SoakError("E8_PREPARED_MATERIAL_SCOPE_MISMATCH")
        translation_evidence = {}
        if news_russian:
            if (
                material.get("madlad_enabled") is not False
                or type(material.get("translate_calls")) is not int
                or material["translate_calls"] != 0
                or material.get("verified") is not True
            ):
                raise SoakError("E8_NEWS_RU_PREPARATION_EVIDENCE_REQUIRED")
            translation_evidence = {"madlad_enabled": False, "translate_calls": 0, "verified": True}
        draft = str(UUID(material["draft_id"]))
        proof = material["evidence_sha256"]
        if not re.fullmatch("[a-f0-9]{64}", proof):
            raise SoakError("E8_MATERIAL_EVIDENCE_REQUIRED")
        active = "verify_prepare"
        expected = {
            k: material[k]
            for k in (
                "profile",
                "instance_id",
                "hour",
                "draft_id",
                "draft_revision",
                "draft_content_sha256",
                "story_id",
                "material_id",
                "evidence_sha256",
            )
        }
        if (
            type(expected["draft_revision"]) is not int
            or expected["draft_revision"] < 1
            or not re.fullmatch("[a-f0-9]{64}", expected["draft_content_sha256"])
        ):
            raise SoakError("E8_DRAFT_PIN_INVALID")
        values["{draft_id}"] = draft
        for key in (
            "observation_id",
            "profile_revision",
            "material_id",
            "story_id",
            "selection_id",
            "job_id",
            "workflow_id",
        ):
            if key in material and isinstance(material[key], str):
                values["{" + key + "}"] = material[key]
        verifier = plan["verify_prepare"]
        module = "soak_verify_" + profile.replace("-", "_") + ".py"
        verify_argv = [
            "/opt/venv/bin/python",
            "/run/e8/" + module,
            *resolve_args(verifier["arguments"], values),
        ]
        verified = execute(verifier, verify_argv, 240 if profile == "trend-media" else 60)
        if any(verified.get(k) != v for k, v in expected.items()):
            raise SoakError("E8_PREPARATION_REPLAY_MISMATCH")
        media_args = []
        if profile == "trend-media":
            media = verified.get("media_sha256")
            if (
                not isinstance(media, list)
                or len(media) != 1
                or not re.fullmatch("[a-f0-9]{64}", media[0])
            ):
                raise SoakError("E8_TREND_MEDIA_PROOF_REQUIRED")
            media_args = ["--expected-media-sha256", media[0]]
        journal.write(
            "prepared",
            profile=profile,
            hour=hour,
            draft_id=draft,
            evidence_sha256=proof,
            draft_content_sha256=verified["draft_content_sha256"],
            draft_revision=verified["draft_revision"],
            material_id=verified["material_id"],
            story_id=verified["story_id"],
            **translation_evidence,
        )
        active = "dispatch"
        journal.write("start_dispatch", profile=profile, hour=hour, draft_id=draft)
        # This is the installed E8 native Hub wrapper; transport output is read from the two separate inboxes.
        role = plan["dispatch"]
        database_args = (
            ["--database-scope", plan["hub_database_scope"]] if "hub_database_scope" in plan else []
        )
        result = execute(
            role,
            [
                "/opt/venv/bin/python",
                "/run/e8/soak_dispatch.py",
                "--profile",
                profile,
                "--draft-id",
                draft,
                "--root",
                role["settings_root"],
                "--inbox-dir",
                role["inbox_dir"],
                "--dsn-file",
                role["dsn_file"],
                "--draft-revision",
                str(verified["draft_revision"]),
                "--draft-sha256",
                verified["draft_content_sha256"],
                *database_args,
                *media_args,
            ],
            180,
        )
        if result["draft_id"] != draft or set(result["routes"]) != {"max", "telegram"}:
            raise SoakError("E8_ROUTE_SET_MISMATCH")
        routes = result["routes"]
        if len({r["dispatch_id"] for r in routes.values()}) != 2 or not all(
            r["synthetic_readback"] is True
            and r["attempts"] == 1
            and re.fullmatch("[a-f0-9]{64}", r["snapshot_hash"])
            for r in routes.values()
        ):
            raise SoakError("E8_READBACK_MISMATCH")
        if media_args and any(r["media_sha256"] != media for r in routes.values()):
            raise SoakError("E8_TREND_MEDIA_READBACK_MISMATCH")
        journal.write("synthetic_routes", profile=profile, hour=hour, draft_id=draft, routes=routes)
        return intake["meets_ingestion_target"] is True
    except Exception as error:
        if active in ("prepare", "dispatch") and quarantine is not None:
            quarantine.set()
        journal.write(
            "stage_failed",
            profile=profile,
            hour=hour,
            stage=active,
            code=str(error) if isinstance(error, SoakError) else type(error).__name__,
        )
        return False


def _capacity_container_pins(plan_or_profiles):
    """Return exact container/image pins for candidate NEWS plans or legacy profiles."""
    if not isinstance(plan_or_profiles, dict):
        raise SoakError("E8_CAPACITY_RUNTIME_PIN_REQUIRED")
    if "provenance" not in plan_or_profiles:
        # Preserve the older role-only helper contract for non-candidate callers.
        roles = {}
        for profile, cfg in plan_or_profiles.items():
            if not isinstance(cfg, dict):
                continue
            for name, role in cfg.items():
                if isinstance(role, dict) and "container_id" in role:
                    cid = role["container_id"]
                    image = role.get("image_id")
                    if cid in roles and image is not None and roles[cid]["image_id"] not in (None, image):
                        raise SoakError("E8_CAPACITY_RUNTIME_PIN_MISMATCH")
                    roles.setdefault(cid, {"labels": [], "image_id": image})["labels"].append(profile + "/" + name)
        if not roles or any(
            not isinstance(cid, str)
            or not re.fullmatch("[0-9a-f]{64}", cid)
            or (
                row["image_id"] is not None
                and (
                    not isinstance(row["image_id"], str)
                    or not re.fullmatch("sha256:[0-9a-f]{64}", row["image_id"])
                )
            )
            for cid, row in roles.items()
        ):
            raise SoakError("E8_CAPACITY_RUNTIME_PIN_REQUIRED")
        return roles

    provenance = plan_or_profiles["provenance"]
    inventory = provenance.get("service_inventory") if isinstance(provenance, dict) else None
    services = provenance.get("services") if isinstance(provenance, dict) else None
    names = provenance.get("compose_service_names") if isinstance(provenance, dict) else None
    if (
        not isinstance(inventory, dict)
        or set(inventory) != {"roles", "workloads", "support"}
        or not isinstance(inventory["roles"], dict)
        or not inventory["roles"]
        or not isinstance(inventory["workloads"], dict)
        or not inventory["workloads"]
        or not isinstance(inventory["support"], list)
        or any(not isinstance(value, str) or not value for value in inventory["roles"].values())
        or any(not isinstance(value, str) or not value for value in inventory["workloads"].values())
        or any(not isinstance(value, str) or not value for value in inventory["support"])
        or len(inventory["support"]) != len(set(inventory["support"]))
        or not isinstance(services, dict)
        or not isinstance(names, list)
        or any(not isinstance(name, str) or not name for name in names)
        or len(names) != len(set(names))
    ):
        raise SoakError("E8_CAPACITY_SERVICE_INVENTORY_INVALID")
    expected_names = (
        set(inventory["roles"].values())
        | set(inventory["workloads"].values())
        | set(inventory["support"])
    )
    if (
        set(inventory["roles"])
        != {"ingestion", "prepare", "verify_prepare", "dispatch", "backlog", "api"}
        or set(inventory["workloads"]) != {"postiz_ui", "profile_api"}
    ):
        raise SoakError("E8_CAPACITY_SERVICE_INVENTORY_INVALID")
    role_values = list(inventory["roles"].values())
    workload_values = list(inventory["workloads"].values())
    api_service = inventory["roles"].get("api")
    overlaps = set(role_values) & set(workload_values)
    if (
        any(not isinstance(value, str) or not value for value in expected_names)
        or len(role_values) != len(set(role_values))
        or len(workload_values) != len(set(workload_values))
        or inventory["workloads"].get("profile_api") != api_service
        or overlaps != {api_service}
        or set(inventory["support"]) & (set(role_values) | set(workload_values))
        or set(names) != expected_names
        or set(services) != expected_names
    ):
        raise SoakError("E8_CAPACITY_SERVICE_INVENTORY_INVALID")
    workload_rows = plan_or_profiles.get("workload_containers")
    if not isinstance(workload_rows, list) or len(workload_rows) != 2:
        raise SoakError("E8_CAPACITY_WORKLOAD_PIN_REQUIRED")
    workloads = {row.get("role"): row for row in workload_rows if isinstance(row, dict)}
    if set(workloads) != {"postiz_ui", "profile_api"}:
        raise SoakError("E8_CAPACITY_WORKLOAD_PIN_REQUIRED")
    for role, row in workloads.items():
        service = inventory["workloads"].get(role)
        evidence = services.get(service) if isinstance(service, str) else None
        if (
            not isinstance(evidence, dict)
            or row.get("service") != service
            or row.get("container_id") != evidence.get("container_id")
            or row.get("image_id") != evidence.get("image_id")
        ):
            raise SoakError("E8_CAPACITY_WORKLOAD_PIN_MISMATCH")
    labels = {}
    for role, service in (*inventory["roles"].items(), *inventory["workloads"].items()):
        labels.setdefault(service, []).append(role)
    for service in inventory["support"]:
        labels.setdefault(service, []).append("support")

    pins = {}
    for service in sorted(expected_names):
        evidence = services[service]
        if not isinstance(evidence, dict):
            raise SoakError("E8_CAPACITY_RUNTIME_PIN_REQUIRED")
        cid, image = evidence.get("container_id"), evidence.get("image_id")
        if (
            not isinstance(cid, str)
            or not re.fullmatch("[0-9a-f]{64}", cid)
            or not isinstance(image, str)
            or not re.fullmatch("sha256:[0-9a-f]{64}", image)
            or cid in pins
        ):
            raise SoakError("E8_CAPACITY_RUNTIME_PIN_REQUIRED")
        pins[cid] = {"labels": ["news/" + service, *sorted(labels.get(service, []))], "image_id": image}
    return pins


def sample_workload_memory(plan_or_profiles):
    pins = _capacity_container_pins(plan_or_profiles)
    rows = docker(
        ["inspect", "--format", "{{.Id}} {{.Image}} {{.State.Pid}} {{.State.StartedAt}}", *sorted(pins)]
    )
    samples = {}
    for row in rows.decode("ascii").splitlines():
        cid, image, pid, started = row.split()
        if cid not in pins or cid in samples or (
            pins[cid]["image_id"] is not None and image != pins[cid]["image_id"]
        ):
            raise SoakError("E8_CAPACITY_SCOPE_MISMATCH")
        samples[cid] = {
            "roles": pins[cid]["labels"],
            "image_id": image,
            "started_at": started,
            **container_memory(cid, int(pid)),
        }
    if samples.keys() != pins.keys():
        raise SoakError("E8_CAPACITY_SCOPE_MISMATCH")
    return samples


def observe(plan, journal, stop, failures):
    previous = None
    while not stop.is_set():
        tick = time.monotonic()
        try:
            row = read_sample(plan["volume"])
            journal.write("guest_resources", **row)
            if previous and (
                row["boot_id"] != previous["boot_id"]
                or row["oom_kills"] != previous["oom_kills"]
                or row["uptime_seconds"] - previous["uptime_seconds"] > 90
            ):
                failures.set()
                journal.write("guest_counter_discontinuity")
            try:
                require_volume_budget(plan, row)
            except SoakError as exc:
                failures.set()
                journal.write("volume_budget_exceeded", code=str(exc))
                stop.set()
            previous = row
        except (OSError, ValueError):
            failures.set()
            journal.write("guest_probe_unavailable")
        try:
            journal.write("workload_memory", containers=sample_workload_memory(plan))
        except (OSError, ValueError, SoakError) as exc:
            failures.set()
            journal.write("workload_memory_unavailable", code=type(exc).__name__)
        with ThreadPoolExecutor(max_workers=4) as pool:
            probes = {
                profile: pool.submit(observe_profile, profile, cfg, journal)
                for profile, cfg in plan["profiles"].items()
            }
            for profile, job in probes.items():
                try:
                    if not job.result():
                        failures.set()
                except Exception as error:
                    journal.write(
                        "profile_probe_failed", profile=profile, code=type(error).__name__
                    )
                    failures.set()
        stop.wait(max(0, 60 - (time.monotonic() - tick)))


def supervise_observer(plan, journal, stop, failures):
    """Fail the run if the resource sampler exits before the controller requests shutdown."""
    reason = "observer_returned"
    try:
        observe(plan, journal, stop, failures)
        if stop.is_set():
            return
    except Exception as error:
        reason = type(error).__name__
    failures.set()
    stop.set()
    journal.write("observer_stopped_unexpectedly", code=reason)


def measure_control_api(role):
    """Run the release's authenticated read probe inside the pinned profile API."""
    verify_container(role)
    probe = Path(__file__).with_name("measure_profile_api.py").read_bytes()
    result = docker(
        ["exec", "-i", role["container_id"], "/opt/venv/bin/python", "-", "--report-only"],
        timeout=65,
        stdin=probe,
    )
    return json.loads(result)


def measure_backlog(role, *arguments):
    verify_container(role)
    probe = Path(__file__).with_name("soak_backlog.py").read_bytes()
    result = docker(
        [
            "exec",
            "-i",
            "-w",
            "/run/e8",
            role["container_id"],
            "/opt/venv/bin/python",
            "-",
            *arguments,
        ],
        timeout=20,
        stdin=probe,
    )
    return json.loads(result)


def backlog_dsn(role):
    if role.get("dsn_file"):
        return role["dsn_file"]
    # Existing plans specified the path as the sole CLI option.
    argv = role.get("argv", [])
    if len(argv) >= 2 and argv[-2] == "--dsn-file":
        return argv[-1]
    raise SoakError("E8_BACKLOG_DSN_REQUIRED")


def observe_profile(profile, plan, journal):
    queue = plan["backlog"]
    stats = measure_backlog(
        queue,
        "--dsn-file",
        backlog_dsn(queue),
        "--bindings-sha256",
        plan["hub_bindings_sha256"],
        "--database-scope",
        plan["hub_database_scope"],
    )
    journal.write("backlog", profile=profile, result=stats)
    timing = measure_control_api(plan["api"])
    journal.write("api", profile=profile, result=timing)
    return (
        stats["job_backlog"] <= queue["max_jobs"]
        and stats["route_backlog"] <= queue["max_routes"]
        and stats["repeated_dispatch_attempts"] == stats["unknown_routes"] == 0
        and timing["instance_id"] == plan["instance_id"]
        and timing["samples"] == 25
        and timing["within_2s"] is True
        and 0 <= timing["p95_ms"] <= 2000
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--hours", type=int, default=HOURS)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument(
        "--news-russian", action="store_true", help="Run the independent NEWS RU workload"
    )
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    plan = json.loads(args.plan.read_bytes())
    plan_profiles = plan.get("profiles")
    if not args.news_russian and isinstance(plan_profiles, dict) and "news" in plan_profiles:
        parser.error("A22N_NEWS_RUSSIAN_FLAG_REQUIRED")
    if args.news_russian:
        try:
            require_news_russian_executable_plan(plan)
        except ExecutionGateError as exc:
            parser.error(str(exc))
    profiles = ("news",) if args.news_russian else PROFILES
    if (
        start.utcoffset() is None
        or start.utcoffset().total_seconds()
        or start.microsecond
        or not 1 <= args.hours <= HOURS
        or set(plan["profiles"]) != set(profiles)
    ):
        parser.error("whole-second UTC start, 1 to 72 hours and the exact profile set are required")
    if time.time() > start.timestamp():
        parser.error("start must be in the future")
    if any(
        type(value) is not int or value < 1
        for value in (plan["min_free_volume_bytes"], plan.get("min_free_volume_inodes", 128))
    ):
        parser.error("positive byte and inode reserves required")
    offset = plan["preparation_offset_seconds"]
    if not 120 <= offset < 3600:
        parser.error("start preparation after the first two poll intervals and within the hour")
    refs = {
        role: set()
        for role in ("ingestion", "prepare", "verify_prepare", "dispatch", "backlog", "api")
    }
    assigned = set()
    bindings = set()
    for profile, cfg in plan["profiles"].items():
        own = {cfg[name]["container_id"] for name in refs}
        if "fact_writer" in cfg:
            if profile != "finance":
                parser.error("finance fact writer requires finance instance")
            verify_container(cfg["fact_writer"])
            own.add(cfg["fact_writer"]["container_id"])
        if assigned & own:
            parser.error("container assigned to multiple instances")
        assigned.update(own)
        if not 1 <= cfg["prepare_timeout"] < 3600 - offset - 180:
            parser.error("prepare timeout must leave time for dispatch in the same hour")
        for name in refs:
            refs[name].add(cfg[name]["container_id"])
            verify_container(cfg[name])
        verify_replay_runtime(cfg["verify_prepare"], profile)
        dispatch = cfg["dispatch"]
        stats = measure_backlog(
            dispatch,
            "--dsn-file",
            dispatch["dsn_file"],
            "--settings-root",
            dispatch["settings_root"],
            "--profile",
            profile,
        )
        binding = stats["bindings_sha256"]
        if binding in bindings:
            parser.error("Hub bindings shared by different profiles")
        bindings.add(binding)
        # Reject a miswired queue monitor before scheduling any preparation.
        cfg["hub_database_scope"] = stats["database_scope"]
        measure_backlog(
            cfg["backlog"],
            "--dsn-file",
            backlog_dsn(cfg["backlog"]),
            "--bindings-sha256",
            binding,
            "--database-scope",
            cfg["hub_database_scope"],
        )
        cfg["hub_bindings_sha256"] = binding
    if any(len(ids) != len(profiles) for ids in refs.values()):
        parser.error("each profile must have its own instances")
    with args.journal.open("x", encoding="utf-8") as stream:
        journal = Journal(stream)
        scope = {"mode": "news-russian"} if args.news_russian else {}
        journal.write("start", start=args.start, requested_hours=args.hours, **scope)
        anchor = time.monotonic() + start.timestamp() - time.time()
        stop, failures = threading.Event(), threading.Event()
        watcher = threading.Thread(target=supervise_observer, args=(plan, journal, stop, failures))
        watcher.start()
        quarantine = {p: threading.Event() for p in profiles}
        try:
            with ThreadPoolExecutor(max_workers=len(profiles)) as pool:
                for hour in range(args.hours):
                    deadline = anchor + hour * 3600 + offset
                    if stop.wait(max(0, deadline - time.monotonic())):
                        break
                    if time.monotonic() - deadline >= 60:
                        journal.write("missed_hour", hour=hour)
                        failures.set()
                        continue
                    jobs = []
                    for p, cfg in plan["profiles"].items():
                        if quarantine[p].is_set():
                            journal.write("profile_requires_reconciliation", profile=p, hour=hour)
                        else:
                            jobs.append(
                                pool.submit(
                                    profile_hour,
                                    p,
                                    cfg,
                                    hour,
                                    args.start,
                                    journal,
                                    quarantine=quarantine[p],
                                    capacity_plan=plan,
                                    news_russian=args.news_russian,
                                )
                            )
                    passed = [j.result() for j in jobs]
                    if not all(passed) or time.monotonic() >= anchor + (hour + 1) * 3600:
                        failures.set()
            stop.wait(max(0, anchor + args.hours * 3600 - time.monotonic()))
        finally:
            stop.set()
            watcher.join()
        journal.write(
            "finished",
            hours=args.hours,
            gaps_or_failed_stages=failures.is_set(),
            full_duration=args.hours == HOURS and time.monotonic() >= anchor + HOURS * 3600,
        )
    return int(failures.is_set())


if __name__ == "__main__":
    raise SystemExit(main())
