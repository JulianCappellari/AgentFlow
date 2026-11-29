import os
import subprocess
import sys
from urllib.parse import quote

from setup import ROOT


if __name__ == "__main__":
    config = ROOT / ".env"
    env = os.environ.copy()
    if "AGENTFLOW_TEST_DATABASE_URL" not in env:
        settings = dict(line.split("=", 1) for line in config.read_text(encoding="utf-8-sig").splitlines()
                        if "=" in line and not line.startswith("#"))
        password = quote(settings["POSTGRES_PASSWORD"], safe="")
        port = env.get("AGENTFLOW_DB_PORT", settings.get("AGENTFLOW_DB_PORT", "5543"))
        env["AGENTFLOW_TEST_DATABASE_URL"] = f"postgresql://agentflow:{password}@127.0.0.1:{port}/postgres"
    raise SystemExit(subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=ROOT, env=env))
