"""Worker lanes (1 LLM + N CPU) and the retention policy."""
import asyncio
import time
from uuid import uuid4

from agentflow.service import purge_retention
from test_agentflow import BASE, answer, create, database, get_run, publish, start, system, tick

__all__ = ["database", "system"]  # Shared fixtures.


def test_slots_only_claim_their_node_kind(system):
    database, engine, client = system
    ai = start(client, publish(client, create(client, "support_ai")), "normal")
    with database.connect(autocommit=True) as connection:
        assert engine.claim(connection, "llm") is None  # The trigger is a CPU node.
        trigger = engine.claim(connection, "cpu")
        assert trigger.node.id == "input"
        asyncio.run(engine.process(connection, trigger))
        assert engine.claim(connection, "cpu") is None  # Next is the model node.
        lane = connection.execute("SELECT lane FROM runs WHERE id=%s", (ai,)).fetchone()["lane"]
        assert lane == "llm"  # CPU lanes now skip this run without locking it.
        step = engine.claim(connection, "llm")
        assert step.node.id == "classify" and str(step.run["id"]) == ai
        status = connection.execute("SELECT status FROM node_runs WHERE run_id=%s AND node_id='classify'", (ai,)).fetchone()
        assert status["status"] == "running"
    # The rolled-back attempts by the CPU lane left no trace.
    events = [item["type"] for item in client.get(f"{BASE}/runs/{ai}/events").json()]
    assert events.count("node.started") == 2


def test_cpu_lane_progresses_while_model_generates(system, monkeypatch):
    database, engine, client = system
    ai = start(client, publish(client, create(client, "support_ai")), "normal")
    fast = start(client, publish(client, create(client)), "normal")
    with database.connect() as connection:
        # Hold the deterministic run back until the model call is in progress.
        connection.execute("UPDATE runs SET available_at=now()+interval '1 hour' WHERE id=%s", (fast,))
    marks = {}

    async def generate(config, value, report):
        with database.connect(autocommit=True) as connection:
            connection.execute("UPDATE runs SET available_at=now() WHERE id=%s", (fast,))
            # The "generation" only ends once the CPU lane has finished the other run. Without concurrent lanes
            # this would never happen and the wait below would time out.
            for _ in range(200):
                status = connection.execute("SELECT status FROM runs WHERE id=%s", (fast,)).fetchone()["status"]
                if status == "succeeded":
                    marks["fast_done_during_generation"] = True
                    break
                await asyncio.sleep(0.05)
        return {"priority": "normal", "summary": "Sintético"}, {"model": config["model"], "duration_ms": 1}

    monkeypatch.setattr(engine.ollama, "chat", generate)

    async def lane(kind):
        with database.connect(autocommit=True) as connection:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                statuses = [row["status"] for row in connection.execute(
                    "SELECT status FROM runs WHERE id = ANY(%s::uuid[])", ([ai, fast],))]
                if all(value == "succeeded" for value in statuses):
                    return
                if not await engine.tick(connection, kind):
                    await asyncio.sleep(0.05)

    async def main():
        await asyncio.gather(lane("llm"), lane("cpu"))

    asyncio.run(main())
    assert get_run(client, ai)["status"] == "succeeded"
    assert get_run(client, fast)["status"] == "succeeded"
    # The deterministic run started and finished while the model call was still in progress.
    assert marks.get("fast_done_during_generation") is True


def test_retention_purges_old_finished_runs_only(system):
    database, engine, client = system
    version = publish(client, create(client))
    old = start(client, version, "normal")
    assert tick(database, engine, old) == "succeeded"
    replay = client.post(f"{BASE}/runs/{old}/retry", json={"idempotency_key": str(uuid4())}).json()["run_id"]
    assert tick(database, engine, replay) == "succeeded"
    recent = start(client, version, "normal")
    assert tick(database, engine, recent) == "succeeded"
    waiting = start(client, version)
    assert tick(database, engine, waiting) == "waiting_approval"
    unknown = start(client, version, "normal")
    assert tick(database, engine, unknown) == "succeeded"
    with database.connect() as connection:
        connection.execute("UPDATE runs SET finished_at=now()-interval '40 days' WHERE id = ANY(%s::uuid[])",
                           ([old, replay, unknown],))
        connection.execute("UPDATE runs SET status='unknown' WHERE id=%s", (unknown,))
        connection.execute("UPDATE runs SET created_at=now()-interval '40 days' WHERE id=%s", (waiting,))
        connection.execute("INSERT INTO sessions VALUES ('expired-session', %s, now()-interval '1 hour')", (str(uuid4()),))
        assert purge_retention(connection, 0) == 0  # Disabled.
        assert connection.execute("SELECT count(*) AS n FROM runs WHERE id=%s", (old,)).fetchone()["n"] == 1
        assert purge_retention(connection, 30) == 2  # Replay first, then its origin.
        remaining = {row["id"] for row in connection.execute(
            "SELECT id::text FROM runs WHERE id = ANY(%s::uuid[])", ([old, replay, recent, waiting, unknown],))}
        assert not connection.execute("SELECT 1 FROM sessions WHERE token_hash='expired-session'").fetchone()
        assert not connection.execute("SELECT 1 FROM run_events WHERE run_id = ANY(%s::uuid[])", ([old, replay],)).fetchone()
    assert remaining == {recent, waiting, unknown}
    assert answer(client, get_run(client, waiting)).status_code == 200
