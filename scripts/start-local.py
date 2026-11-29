import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

from setup import ROOT, setup


def environment(config: Path):
    values = os.environ.copy()
    for line in config.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        values.setdefault(key.strip(), value.strip().removeprefix("'").removesuffix("'"))
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true", help="Start PostgreSQL, apply migrations and exit.")
    parser.add_argument("--production", action="store_true", help="Serve the existing Next.js production build.")
    args = parser.parse_args()
    setup()
    env = environment(ROOT / ".env")
    db_port = env.get("AGENTFLOW_DB_PORT", "5543")
    password = quote(env["POSTGRES_PASSWORD"], safe="")
    env.setdefault("DATABASE_URL", f"postgresql://agentflow:{password}@127.0.0.1:{db_port}/agentflow")
    env["PYTHONPATH"] = str(ROOT / "apps/api")
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    if not os.environ.get("DATABASE_URL") and env["DATABASE_URL"].startswith("postgresql://agentflow:"):
        subprocess.run(["docker", "compose", "--env-file", ".env", "-f", "infra/compose.yaml",
                        "-f", "infra/compose.native.yaml", "up", "-d", "--wait", "db"],
                       cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "scripts/migrate.py"], cwd=ROOT, env=env, check=True)
    if args.check_only:
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("Install Node.js before starting the frontend.")
    api_port = env.get("AGENTFLOW_API_PORT", "8000")
    web_port = env.get("AGENTFLOW_WEB_PORT", "3000")
    env["AGENTFLOW_API_URL"] = f"http://127.0.0.1:{api_port}"
    commands = [
        (ROOT, [sys.executable, "-m", "uvicorn", "agentflow.api:create_app", "--factory", "--host",
                "127.0.0.1", "--port", api_port, "--no-access-log"]),
        (ROOT, [sys.executable, "apps/worker/main.py"]),
        (ROOT / "apps/web", [npm, "run", "start" if args.production else "dev", "--", "-p", web_port]),
    ]
    processes = []
    try:
        for cwd, command in commands:
            processes.append(subprocess.Popen(command, cwd=cwd, env=env))
        print(f"AgentFlow is starting at http://127.0.0.1:{web_port}", flush=True)
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        raise RuntimeError("An AgentFlow process exited. Check the preceding logs.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T"], capture_output=True)
                else:
                    process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
