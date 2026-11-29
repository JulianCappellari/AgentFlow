"""Sustained-load measurement against the running local install (RNF-02, RNF-03).

Creates two temporary workflows (deterministic and Ollama), submits a steady mix of runs for --duration seconds,
auto-approves the critical ones, samples memory (host, WSL VM, Ollama, containers) and VRAM, then deletes the
temporary workflows with all their runs. Only synthetic tickets from the frozen dataset are used.
"""
import argparse
import json
import random
import subprocess
import threading
import time
from datetime import datetime, timezone
from statistics import median, quantiles

import httpx

from setup import ROOT

POWERSHELL = """$os = Get-CimInstance Win32_OperatingSystem
$sum = { param($pattern) ((Get-Process | Where-Object { $_.ProcessName -match $pattern } | Measure-Object WorkingSet64 -Sum).Sum) }
@{ total = $os.TotalVisibleMemorySize * 1KB; free = $os.FreePhysicalMemory * 1KB;
   vm = (& $sum '^vmmem'); ollama = (& $sum '^ollama|^llama') } | ConvertTo-Json -Compress"""


def p95(values):
    return round(quantiles(values, n=20, method="inclusive")[18], 1) if len(values) >= 2 else (values[0] if values else None)


def summary(values):
    return {"n": len(values), "median": round(median(values), 1) if values else None, "p95": p95(values),
            "max": round(max(values), 1) if values else None}


def gib(value):
    return round(value / 2**30, 2)


def sample():
    host = json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", POWERSHELL],
                                     capture_output=True, text=True, check=True).stdout)
    stats = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.MemUsage}}"],
                           capture_output=True, text=True, check=True).stdout.splitlines()
    containers = 0.0
    units = {"KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "B": 1}
    for line in stats:
        name, usage = line.split("|")
        if name.startswith("agentflow-") and "ui-check" not in name:
            amount = usage.split("/")[0].strip()
            unit = next(key for key in units if amount.endswith(key))
            containers += float(amount.removesuffix(unit)) * units[unit]
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.strip()
    used_vram = int(gpu.split(",")[0]) if gpu else None
    return {"host_used": host["total"] - host["free"], "host_total": host["total"], "wsl_vm": host["vm"] or 0,
            "ollama": host["ollama"] or 0, "containers": containers, "vram_mib": used_vram}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=600)
    parser.add_argument("--cpu-per-second", type=float, default=1.0)
    parser.add_argument("--ai-interval", type=float, default=4.0)
    parser.add_argument("--keep", action="store_true", help="Keep the temporary workflows and runs.")
    args = parser.parse_args()
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
               if "=" in line and not line.startswith("#"))
    origin = env["PUBLIC_ORIGIN"]
    active_cap = int(env.get("MAX_ACTIVE_RUNS", "20")) - 4
    tickets = json.loads((ROOT / "evals/datasets/support-v1.json").read_text(encoding="utf-8-sig"))
    random.seed(7)

    def client():
        session = httpx.Client(base_url=f"{origin}/api/v1", headers={"Origin": origin}, trust_env=False, timeout=15)
        session.post("/session", json={"key": env["AGENTFLOW_ACCESS_KEY"]}).raise_for_status()
        return session

    admin = client()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    flows = {}
    for kind, template in (("cpu", "support_demo"), ("ai", "support_ai")):
        workflow = admin.post("/workflows", json={"name": f"Prueba de carga {kind} {stamp}", "template": template}).json()["id"]
        version = admin.post(f"/workflows/{workflow}/publish", json={"revision": 0}).json()["id"]
        flows[kind] = {"workflow": workflow, "version": version}

    submitted, rejected, api_ms, samples = {}, [], [], []
    stop = threading.Event()
    lock = threading.Lock()

    def active():
        with lock:
            return sum(1 for item in submitted.values() if item["status"] in {"queued", "running", "waiting_approval"})

    def submit(session, kind):
        if active() >= active_cap:
            return
        expected, ticket = random.choice(tickets)
        body = {"ticket": ticket} if kind == "ai" else {"ticket": ticket, "priority": expected}
        started = time.perf_counter()
        response = session.post(f"/versions/{flows[kind]['version']}/runs", json={"input": body, "idempotency_key": f"load-{time.time_ns()}"})
        api_ms.append((time.perf_counter() - started) * 1000)
        if response.status_code == 202:
            with lock:
                submitted[response.json()["run_id"]] = {"kind": kind, "status": "queued"}
        else:
            rejected.append(response.json().get("code"))

    def producer():
        session = client()
        next_cpu = next_ai = time.monotonic()
        end = time.monotonic() + args.duration
        while time.monotonic() < end:
            now = time.monotonic()
            if now >= next_cpu:
                submit(session, "cpu")
                next_cpu += 1 / args.cpu_per_second
            if now >= next_ai:
                submit(session, "ai")
                next_ai += args.ai_interval
            time.sleep(0.05)
        session.close()

    def observer():
        session = client()
        while not stop.is_set():
            for item in session.get("/approvals").json():
                if item["run_id"] in submitted:
                    session.post(f"/approvals/{item['id']}/decide", json={"decision": "approved", "payload_hash": item["payload_hash"]})
            for kind in flows:
                started = time.perf_counter()
                rows = session.get(f"/runs?workflow_id={flows[kind]['workflow']}&limit=100").json()
                api_ms.append((time.perf_counter() - started) * 1000)
                with lock:
                    for row in rows:
                        if row["id"] in submitted:
                            submitted[row["id"]].update(status=row["status"], created=row["created_at"],
                                                        finished=row["finished_at"], error=row["error_code"])
            time.sleep(1)
        session.close()

    def sampler():
        while not stop.is_set():
            try:
                samples.append(sample())
            except (subprocess.CalledProcessError, ValueError, KeyError, StopIteration):
                pass
            time.sleep(3)

    baseline = sample()
    threads = [threading.Thread(target=target, daemon=True) for target in (observer, sampler)]
    for thread in threads:
        thread.start()
    producing = threading.Thread(target=producer)
    started = time.monotonic()
    producing.start()
    producing.join()
    drain_deadline = time.monotonic() + 180
    while active() and time.monotonic() < drain_deadline:
        time.sleep(1)
    elapsed = time.monotonic() - started
    stop.set()
    for thread in threads:
        thread.join(timeout=10)

    def latency(kind):
        values = []
        for item in submitted.values():
            if item["kind"] == kind and item.get("finished"):
                values.append((datetime.fromisoformat(item["finished"]) - datetime.fromisoformat(item["created"])).total_seconds())
        return summary(values)

    statuses = {kind: dict(sorted({status: sum(1 for item in submitted.values() if item["kind"] == kind and item["status"] == status)
                                   for status in {item["status"] for item in submitted.values()}}.items()))
                for kind in flows}
    peak = {key: max(item[key] or 0 for item in samples) for key in ("host_used", "wsl_vm", "ollama", "containers", "vram_mib")} if samples else {}
    report = {
        "date": stamp, "duration_seconds": args.duration, "elapsed_with_drain_seconds": round(elapsed, 1),
        "load": {"cpu_runs_per_second": args.cpu_per_second, "ai_run_interval_seconds": args.ai_interval, "active_cap": active_cap},
        "settings": {key: env.get(key, "default") for key in ("MODEL_TAG", "MAX_CONTEXT", "MAX_CONCURRENT_LLM", "MAX_CPU_TASKS")},
        "runs_by_status": statuses, "admission_rejections": dict(sorted({code: rejected.count(code) for code in set(rejected)}.items())),
        "errors": sorted({item.get("error") for item in submitted.values() if item.get("error")}),
        "run_latency_seconds": {"deterministic": latency("cpu"), "ollama": latency("ai")},
        "throughput_runs_per_minute": round(sum(1 for item in submitted.values() if item.get("finished")) / (elapsed / 60), 1),
        "api_latency_ms_under_load": summary(api_ms),
        "memory_gib": {
            "host_total": gib(baseline["host_total"]), "host_used_before": gib(baseline["host_used"]),
            "host_used_peak": gib(peak.get("host_used", 0)), "wsl_vm_peak": gib(peak.get("wsl_vm", 0)),
            "ollama_peak": gib(peak.get("ollama", 0)), "agentflow_containers_peak": gib(peak.get("containers", 0)),
            "target_host_total_below": 28,
        },
        "vram_mib_peak": peak.get("vram_mib"), "samples": len(samples),
    }
    if not args.keep:
        for kind in flows:
            admin.delete(f"/workflows/{flows[kind]['workflow']}").raise_for_status()
        report["cleanup"] = "temporary workflows and runs deleted"
    admin.delete("/session")
    output = ROOT / "evals" / f"load-test-{stamp}.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
