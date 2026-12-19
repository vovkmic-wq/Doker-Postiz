"""Report maintenance failures and recoveries to the local system journal."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

# Maximum age of a completed run, including the usual timer interval.
CHECKS = {
    "vm113": {
        "max-postiz-storage-observer@news-ru-vm113": (180, "Проверьте замеры и подпись снимка."),
        "news113-full-checkpoint": (2100, "Проверьте том архива и восстановление копии."),
        "news113-archive-consolidate": (2400, "Проверьте квитанции и свободное место."),
        "news113-rss-staging": (900, "Проверьте C05, допуск и временный каталог SQLite."),
        "news113-storage-compatibility": (1200, "Сверьте образы и политику хранилища."),
        "news113-sender-preflight": (1200, "Проверьте готовность отправителей без отправки."),
    },
    "omv": {
        "news113-import": (2700, "Проверьте передачу архива и выпуск подписанного комплекта."),
        "news113-evidence": (1800, "Проверьте получение замеров VM113."),
    },
}


def classify(timer, service, now, limit):
    if any(unit.get("LoadState") != "loaded" for unit in (timer, service)):
        return "UNIT_MISSING"
    if timer.get("ActiveState") != "active":
        return "TIMER_OFF"
    state = service.get("ActiveState")
    if state == "failed" or service.get("Result") not in ("success", None):
        return "RUN_FAILED"
    if state not in ("active", "activating", "inactive", "deactivating"):
        return "STATE_UNKNOWN"
    if state == "activating" and "LastCompletion" in service:
        completed = int(service["LastCompletion"]) / 1_000_000
        if not completed:
            return None if now <= limit else "NO_COMPLETION"
        if not 0 <= now - completed <= limit:
            return "STALE"
        return "OK" if service.get("Result") == "success" else "STATE_UNKNOWN"
    finished = int(service.get("ExecMainExitTimestampMonotonic", "0")) / 1_000_000
    if not finished or state != "inactive":
        # During a run keep an earlier incident open until successful completion.
        started = int(service.get("ExecMainStartTimestampMonotonic", "0")) / 1_000_000
        if state != "inactive" and started and 0 <= now - started <= limit:
            return None
        return None if now <= limit else "NO_COMPLETION"
    if not 0 <= now - finished <= limit:
        return "STALE"
    return "OK" if service.get("Result") == "success" else "STATE_UNKNOWN"


def last_completion(name):
    # A new oneshot run clears ExecMainExitTimestampMonotonic immediately.
    result = subprocess.run(
        ["/usr/bin/journalctl", "-b", "--no-pager", "-n", "1", "-o", "json",
         "_PID=1", "UNIT=" + name, "JOB_TYPE=start",
         "MESSAGE_ID=39f53479d3a045ac8e11786248231fbf",
         "MESSAGE_ID=be02cf6855d2428ba40df7e9d022f03d"],
        timeout=4, capture_output=True, text=True, check=True,
    )
    event = json.loads(result.stdout) if result.stdout.strip() else {}
    if event and event.get("JOB_RESULT") != "done":
        return "failed"
    return event.get("__MONOTONIC_TIMESTAMP", "0")


def read_unit(name):
    fields = "LoadState,ActiveState,Result,ExecMainExitTimestampMonotonic,ExecMainStartTimestampMonotonic"
    result = subprocess.run(
        ["/usr/bin/systemctl", "show", name, "-p", fields],
        timeout=4, capture_output=True, text=True, check=True,
    )
    unit = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if name == "max-postiz-storage-observer@news-ru-vm113.service" and unit.get("ActiveState") == "activating":
        unit["LastCompletion"] = last_completion(name)
        if unit["LastCompletion"] == "failed":
            unit["Result"] = "failed"
    return unit


def review(host, previous, read=read_unit, clock=time.monotonic):
    alerts = dict(previous)
    messages = []
    for name, (limit, action) in CHECKS[host].items():
        try:
            status = classify(read(name + ".timer"), read(name + ".service"), clock(), limit)
        except (OSError, ValueError, subprocess.SubprocessError):
            status = "PROBE_FAILED"
        if status is None or status == previous.get(name, "OK"):
            continue
        if status == "OK":
            alerts.pop(name, None)
            messages.append(f"<5>NEWS RU {host} {name} RECOVERED. Проверка прошла.")
        else:
            alerts[name] = status
            messages.append(f"<3>NEWS RU {host} {name} {status}. {action} journalctl -u {name}.service")
    return alerts, messages


def main(host):
    path = Path(os.environ["STATE_DIRECTORY"]) / "incidents.json"
    previous = json.loads(path.read_bytes()) if path.exists() else {}
    alerts, messages = review(host, previous)
    for message in messages:
        print(message, flush=True)
    if alerts != previous or not path.exists():
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(alerts, sort_keys=True), encoding="utf-8")
        tmp.replace(path)


if __name__ == "__main__":
    main(sys.argv[1])
