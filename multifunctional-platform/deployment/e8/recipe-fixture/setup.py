"""Initialize a dedicated VM113 recipe PG/C05 island without contacting models or delivery targets."""

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import subprocess
import time


PG = "sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f"
ROLES = ("S02", "S04", "S08", "S09", "S10", "S12", "S13", "S14", "S15")
PROFILES = Path("context/multifunctional-platform/profiles")


def run(*cmd, data=None):
    return subprocess.run(cmd, input=data, capture_output=True, check=True).stdout.decode().strip()


def setup(root):
    root = root.resolve()
    manifest = json.loads((root / "manifest.json").read_bytes())
    if manifest["agent"] != "0.15.28" or not (root / "build.complete").is_file():
        raise ValueError("RECIPE_BUILD_RECEIPT_REQUIRED")
    prefix = "e8_recipe_" + manifest["commit"][:7]
    marker = "recipe.fixture=" + root.name
    fixture = root / "fixture"
    if fixture.exists() and any(p.is_file() for p in fixture.rglob("*")):
        raise ValueError("RECIPE_FIXTURE_ALREADY_INITIALIZED")
    fixture.mkdir(mode=0o700, exist_ok=True)
    private = fixture / "keys"
    private.mkdir(mode=0o700, exist_ok=True)
    for name in ("runtime", "editorial", "seed"):
        folder = fixture / name
        folder.mkdir(mode=0o700, exist_ok=True)
        os.chown(folder, 10001, 10001)

    def write(name, data):
        path = private / name
        with path.open("xb") as stream:
            stream.write(data.encode() if isinstance(data, str) else data)
        os.chown(path, 10001, 10001)
        path.chmod(0o400)
        return path

    def mount(source, target):
        return ["--mount", f"type=bind,src={source},dst={target},readonly"]

    ids = run("docker", "network", "ls", "-q").split()
    networks = json.loads(run("docker", "network", "inspect", *ids))
    occupied = [
        ipaddress.ip_network(c["Subnet"], strict=False)
        for n in networks
        for c in (n.get("IPAM", {}).get("Config") or [])
        if c.get("Subnet")
    ]
    occupied += [
        ipaddress.ip_network(row["dst"], strict=False)
        for row in json.loads(run("ip", "-j", "-4", "route"))
        if row.get("dst", "default") != "default"
    ]
    block = next(
        b
        for b in ipaddress.ip_network("198.18.128.0/17").subnets(new_prefix=24)
        if not any(b.overlaps(x) for x in occupied if x.version == 4)
    )
    for net, subnet in zip(("recept", "language", "madlad", "ministral"), block.subnets(new_prefix=27)):
        name = prefix + "_" + net
        run("docker", "network", "create", "--internal", "--subnet", str(subnet), "--label", marker, name)
        if run("docker", "network", "inspect", "-f", "{{.Internal}}", name) != "true":
            raise ValueError("RECIPE_INTERNAL_NETWORK_REQUIRED")
    net = prefix + "_recept"
    tokens = {r: secrets.token_urlsafe(36) for r in ROLES}
    creds = [
        {"role": r, "subject": "recipe-" + r.lower(), "token_sha256": hashlib.sha256(t.encode()).hexdigest()}
        for r, t in tokens.items()
    ]
    for role, token in tokens.items():
        write(role.lower() + ".token", token)
    write(
        "s06.json",
        json.dumps(
            {
                "credentials": [
                    {**c, "read_scopes": ["preparation"], "write_scopes": ["preparation"]}
                    for c in creds
                    if c["role"] != "S04"
                ]
            }
        ),
    )
    write("callers.json", json.dumps({"credentials": creds}))
    for key in ("claim", "permit", "provider"):
        write(key, secrets.token_urlsafe(48))
    pem = run("openssl", "genpkey", "-algorithm", "Ed25519") + "\n"
    write("sign.pem", pem)
    public = run("openssl", "pkey", "-pubout", data=pem.encode()) + "\n"
    write("verify.pem", public)
    write("pin-keys.json", json.dumps({"keys": {"recipe-test-key": public}}))
    pgpw = secrets.token_urlsafe(32)
    passwords = {app: secrets.token_urlsafe(32) for app in ("s03", "s04")}
    for app, pw in passwords.items():
        write(app + ".dsn", f"postgresql://{app}:{pw}@recipe-db:5432/recipe_{app}")
    write("pg.token", pgpw)
    for name in ("pg", "s06"):
        run("docker", "volume", "create", "--label", marker, prefix + "_" + name)
    pg = prefix + "_db"
    run(
        "docker",
        "run",
        "-d",
        "--pull",
        "never",
        "--restart",
        "no",
        "--memory",
        "256m",
        "--memory-swap",
        "256m",
        "--cpus",
        "0.7",
        "--label",
        marker,
        "--network",
        net,
        "--network-alias",
        "recipe-db",
        "--name",
        pg,
        *mount(private / "pg.token", "/run/secrets/pg"),
        "-e",
        "POSTGRES_PASSWORD_FILE=/run/secrets/pg",
        "-v",
        prefix + "_pg:/var/lib/postgresql/data",
        PG,
        "postgres",
        "-c",
        "shared_buffers=16MB",
        "-c",
        "max_connections=24",
    )
    for _ in range(60):
        ready = (
            subprocess.run(
                ["docker", "exec", pg, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"], capture_output=True
            ).returncode
            == 0
        )
        if ready:
            break
        time.sleep(1)
    else:
        raise ValueError("RECIPE_PG_NOT_READY")
    # The root-only bootstrap file contains passwords only inside the private fixture.
    for app, pw in passwords.items():
        database = "recipe_" + app
        sql = f"CREATE ROLE {app} LOGIN PASSWORD '{pw}'; CREATE DATABASE {database} OWNER {app}; REVOKE CONNECT ON DATABASE {database} FROM PUBLIC;"
        run(
            "docker",
            "exec",
            "-i",
            pg,
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            data=sql.encode(),
        )
        schema = (
            root / PROFILES / ("state_store_schema.sql" if app == "s03" else "job_api_schema.sql")
        ).read_bytes()
        run(
            "docker",
            "exec",
            "-i",
            pg,
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            database,
            data=f"SET ROLE {app}; CREATE SCHEMA {app};\n".encode() + schema,
        )
    artifact = (root / "artifact-store.image-id").read_text().strip()
    run(
        "docker",
        "run",
        "-d",
        "--pull",
        "never",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--restart",
        "no",
        "--memory",
        "180m",
        "--memory-swap",
        "180m",
        "--cpus",
        "0.5",
        "--label",
        marker,
        "--network",
        net,
        "--network-alias",
        "artifact-store",
        "--name",
        prefix + "_s06",
        "--tmpfs",
        "/tmp:rw,mode=1777,size=16m",
        "-v",
        prefix + "_s06:/var/lib/s06",
        *mount(private / "s06.json", "/run/secrets/callers"),
        *mount(private / "sign.pem", "/run/secrets/pin_key"),
        "-e",
        "S06_HOST=0.0.0.0",
        "-e",
        "S06_PORT=8000",
        "-e",
        "S06_PIN_KEY_ID=recipe-test-key",
        "-e",
        "S06_CREDENTIALS_FILE=/run/secrets/callers",
        "-e",
        "S06_PIN_PRIVATE_KEY_FILE=/run/secrets/pin_key",
        artifact,
    )
    print(
        json.dumps(
            {
                "prefix": prefix,
                "internal_networks": 4,
                "pg": pg,
                "c05": prefix + "_s06",
                "agent": manifest["agent"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    setup(parser.parse_args().root)
