import json
import os
import secrets
import shutil
import subprocess
import sys
from urllib.parse import quote
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from setup import ROOT


if __name__ == "__main__":
    settings = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
                    if "=" in line and not line.startswith("#"))
    password = quote(settings["POSTGRES_PASSWORD"], safe="")
    db_port = os.environ.get("AGENTFLOW_DB_PORT", settings.get("AGENTFLOW_DB_PORT", "5543"))
    admin = f"postgresql://agentflow:{password}@127.0.0.1:{db_port}/postgres"
    db_name = f"agentflow_e2e_{uuid4().hex}"
    web_port = os.environ.get("AGENTFLOW_E2E_PORT", "3100")
    env = os.environ | {
        "DATABASE_URL": make_conninfo(admin, dbname=db_name),
        "AGENTFLOW_ACCESS_KEY": secrets.token_urlsafe(32),
        "AGENTFLOW_CONNECTORS": '{"receptor-local-prueba":"https://127.0.0.1/tickets"}',
        "PUBLIC_ORIGIN": f"http://127.0.0.1:{web_port}",
        "AGENTFLOW_WEB_PORT": web_port,
        "AGENTFLOW_API_PORT": os.environ.get("AGENTFLOW_E2E_API_PORT", "8100"),
        "AGENTFLOW_NEXT_DIST_DIR": ".next-e2e",
        "AGENTFLOW_TEST_ROOT": str(ROOT),
    }
    if os.environ.get("AGENTFLOW_E2E_EXTERNAL") == "1":
        # Opt-in: a public echo service acts as the authorized receiver. Only synthetic payloads are sent.
        env["AGENTFLOW_CONNECTORS"] = json.dumps({
            "receptor-local-prueba": "https://127.0.0.1/tickets",
            "eco-externo": "https://httpbin.org/post",
            "eco-error": "https://httpbin.org/status/500",
            "eco-lento": "https://httpbin.org/delay/10",  # Answers after 10 s; the worker reads for 10 s.
        })
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
        try:
            code = subprocess.call([npm, "run", "test:e2e", "--", *sys.argv[1:]], cwd=ROOT / "apps/web", env=env)
        finally:
            connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(db_name)))
    raise SystemExit(code)
