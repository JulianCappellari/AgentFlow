import argparse
import json
import time
from uuid import uuid4

import httpx

from setup import ROOT


def verify(client, body):
    workflows = client.get("/workflows").raise_for_status().json()
    current = next((item for item in workflows if item["name"] == body["name"]), None)
    if current is None:
        current = client.post("/workflows", json=body).raise_for_status().json()
    flow = client.get(f"/workflows/{current['id']}").raise_for_status().json()
    version = client.post(f"/workflows/{flow['id']}/publish", json={"revision": flow["revision"]}).raise_for_status().json()
    result = client.post(
        f"/versions/{version['id']}/runs",
        json={"input": {"ticket": "¿Cómo cambio el idioma de la app?", "priority": "normal"}, "idempotency_key": str(uuid4())},
    ).raise_for_status().json()
    path = f"/runs/{result['run_id']}"
    with client.stream("GET", f"{path}/stream", timeout=6) as stream:
        stream.raise_for_status()
        assert "text/event-stream" in stream.headers["content-type"]
        first_event = next(line for line in stream.iter_lines() if line.startswith("data: "))
        assert json.loads(first_event[6:])["type"] == "run.queued"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        run = client.get(path).raise_for_status().json()
        if run["status"] in {"failed", "cancelled", "unknown"}:
            raise RuntimeError(f"Execution ended with {run['error_code']}.")
        if run["status"] == "succeeded":
            assert run["result"]["priority"] == "normal" and run["artifacts"]
            print(json.dumps({"workflow": body["name"], "status": run["status"], "artifacts": len(run["artifacts"]),
                              "events": run["event_seq"], "sse": "first persisted event received"}))
            return
        time.sleep(0.5)
    raise RuntimeError("Execution timed out.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ollama", action="store_true")
    args = parser.parse_args()
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
               if "=" in line and not line.startswith("#"))
    origin = env["PUBLIC_ORIGIN"]
    body = {"name": "Ejemplo · Clasificación con IA" if args.ollama else "Ejemplo · Clasificación de soporte",
            "description": "Flujo de ejemplo con datos sintéticos.", "template": "support_ai" if args.ollama else "support_demo"}
    with httpx.Client(base_url=f"{origin}/api/v1", headers={"Origin": origin}, trust_env=False, timeout=6) as client:
        client.post("/session", json={"key": env["AGENTFLOW_ACCESS_KEY"]}).raise_for_status()
        try:
            if args.ollama and not client.get("/models").raise_for_status().json()["available"]:
                raise SystemExit("Ollama is not reachable from the running API.")
            verify(client, body)
        finally:
            client.delete("/session").raise_for_status()
