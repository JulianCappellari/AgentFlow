import argparse
import json
import time
from statistics import median, quantiles

import httpx

from setup import ROOT


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if args.samples < 2:
        parser.error("At least two samples are required.")
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
               if "=" in line and not line.startswith("#"))
    origin = env["PUBLIC_ORIGIN"]
    timings = []
    with httpx.Client(base_url=f"{origin}/api/v1", headers={"Origin": origin}, trust_env=False, timeout=5) as client:
        client.post("/session", json={"key": env["AGENTFLOW_ACCESS_KEY"]}).raise_for_status()
        try:
            client.get("/workflows?limit=10").raise_for_status()
            for _ in range(args.samples):
                started = time.perf_counter()
                client.get("/workflows?limit=10").raise_for_status()
                timings.append((time.perf_counter() - started) * 1000)
        finally:
            client.delete("/session").raise_for_status()
    print(json.dumps({"samples": len(timings), "route": "GET /v1/workflows?limit=10",
                      "median_ms": round(median(timings), 2), "p95_ms": round(quantiles(timings, n=20)[18], 2)}))
