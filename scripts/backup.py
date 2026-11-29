import argparse
import hashlib
import json
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from setup import ROOT


COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "infra/compose.yaml", "exec", "-T", "db"]


def run(*args, **kwargs):
    return subprocess.run([*COMPOSE, *args], cwd=ROOT, check=True, **kwargs)


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def backup(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = output.with_suffix(output.suffix + ".json")
    if output.exists() or manifest.exists():
        raise SystemExit("Choose a new backup filename.")
    partial = output.with_suffix(output.suffix + ".partial")
    with partial.open("xb") as file:
        run("pg_dump", "-U", "agentflow", "-d", "agentflow", "--format=custom", "--no-owner", "--no-privileges", stdout=file)
    partial.rename(output)
    with manifest.open("x", encoding="utf-8") as file:
        json.dump({"created_at": datetime.now(timezone.utc).isoformat(), "sha256": checksum(output)}, file, indent=2)
    print(f"Backup ready: {output}")


def verify(archive):
    expected = json.loads(archive.with_suffix(archive.suffix + ".json").read_text(encoding="utf-8"))["sha256"]
    if checksum(archive) != expected:
        raise SystemExit("Backup checksum mismatch.")
    database = f"agentflow_restore_{uuid4().hex}"
    run("createdb", "-U", "agentflow", database)
    try:
        with archive.open("rb") as file:
            run("pg_restore", "-U", "agentflow", "-d", database, "--exit-on-error", "--no-owner", "--no-privileges", stdin=file)
        run("psql", "-U", "agentflow", "-d", database, "-v", "ON_ERROR_STOP=1", "-c",
            "SELECT (SELECT count(*) FROM schema_migrations) AS migrations, "
            "(SELECT count(*) FROM workflows) AS workflows, (SELECT count(*) FROM runs) AS runs;")
    finally:
        run("dropdb", "-U", "agentflow", database)
    print("Backup checksum valid and restore verified in an isolated database.")


RTO_SECONDS = 2 * 3600
TABLES = ("workflows", "versions", "runs", "run_events")


def newest(path):
    if path.is_dir():
        archives = sorted(path.glob("agentflow-*.dump"))
        if not archives:
            raise SystemExit(f"No archives in {path}.")
        return archives[-1]
    return path


def drill(archive):
    """Restore into a separate, throwaway PostgreSQL instance and compare with the manifest (RNF-09)."""
    manifest = json.loads(archive.with_suffix(archive.suffix + ".json").read_text(encoding="utf-8"))
    started = time.perf_counter()
    if checksum(archive) != manifest["sha256"]:
        raise SystemExit("Backup checksum mismatch.")
    name = f"agentflow-restore-drill-{secrets.token_hex(4)}"
    password = secrets.token_urlsafe(16)
    subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-e", f"POSTGRES_PASSWORD={password}",
                    "-e", "POSTGRES_USER=agentflow", "-e", "POSTGRES_DB=agentflow", "postgres:18-alpine"],
                   check=True, capture_output=True)
    try:
        for _ in range(120):
            ready = subprocess.run(["docker", "exec", name, "pg_isready", "-U", "agentflow", "-d", "agentflow", "-h", "127.0.0.1"],
                                   capture_output=True)
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise SystemExit("The drill instance did not start.")
        with archive.open("rb") as file:
            subprocess.run(["docker", "exec", "-i", name, "pg_restore", "-U", "agentflow", "-d", "agentflow",
                            "--exit-on-error", "--no-owner", "--no-privileges"], stdin=file, check=True)
        query = "SELECT " + ",".join(f"(SELECT count(*) FROM {table})" for table in TABLES) +                 ",(SELECT string_agg(name, ' ' ORDER BY name) FROM schema_migrations)"
        output = subprocess.run(["docker", "exec", name, "psql", "-U", "agentflow", "-d", "agentflow", "-At", "-F", "|",
                                 "-v", "ON_ERROR_STOP=1", "-c", query], check=True, capture_output=True, text=True).stdout.strip()
        *values, migrations = output.split("|")
        restored = dict(zip(TABLES, map(int, values)))
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    elapsed = round(time.perf_counter() - started, 2)
    expected = manifest.get("counts")
    matches = expected is None or all(restored[key] == expected[key] for key in expected)
    report = {"archive": archive.name, "created_at": manifest["created_at"], "restored": restored,
              "expected": expected, "migrations": migrations.split(), "counts_match": matches,
              "restore_seconds": elapsed, "rto_seconds": RTO_SECONDS, "within_rto": elapsed <= RTO_SECONDS}
    print(json.dumps(report, indent=2))
    if not matches:
        raise SystemExit("Restored counts differ from the manifest.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["create", "verify", "drill"],
                        help="drill restores into a separate temporary PostgreSQL container and reports the restore time.")
    parser.add_argument("file", type=Path, help="Archive, or a directory to use its newest archive (verify/drill).")
    args = parser.parse_args()
    target = args.file.resolve()
    {"create": backup, "verify": verify, "drill": drill}[args.mode](target if args.mode == "create" else newest(target))
