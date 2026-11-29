import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from agentflow.api import COOKIE, build_app, token_hash
from agentflow.config import Settings
from agentflow.database import Database, TERMINAL
from agentflow.engine import Engine
from agentflow.integrations import NodeError


KEY = "integration-fixture-key-01234567890123456789"
ORIGIN = "http://127.0.0.1:3000"
BASE = "/v1"


@pytest.fixture(scope="module")
def database():
    url = os.getenv("AGENTFLOW_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set AGENTFLOW_TEST_DATABASE_URL or run scripts/test-backend.py.")
    params = conninfo_to_dict(url)
    assert params.get("host", "127.0.0.1") in {"localhost", "127.0.0.1"}, "Use local test PostgreSQL."
    name = f"agentflow_test_{uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        isolated = Database(make_conninfo(url, dbname=name))
        try:
            isolated.migrate()
            isolated.migrate()
            yield isolated
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture
def system(database):
    settings = Settings(database.url, KEY, connectors={"case": "https://receiver.example.test/intake"})
    engine = Engine(database, settings)
    client = TestClient(build_app(settings), headers={"Origin": ORIGIN})
    assert client.post(f"{BASE}/session", json={"key": KEY}).status_code == 200
    yield database, engine, client
    client.close()


def create(client, template="support_demo"):
    response = client.post(f"{BASE}/workflows", json={"name": f"Synthetic {uuid4().hex[:6]}", "template": template})
    assert response.status_code == 201, response.text
    workflow_id = response.json()["id"]
    return workflow(client, workflow_id)


def workflow(client, workflow_id):
    return client.get(f"{BASE}/workflows/{workflow_id}").json()


def save(client, flow, draft=None):
    body = {key: flow[key] for key in ("name", "description", "revision")}
    response = client.put(f"{BASE}/workflows/{flow['id']}/draft", json=body | {"graph": draft or flow["draft"]})
    return response


def publish(client, flow):
    response = client.post(f"{BASE}/workflows/{flow['id']}/publish", json={"revision": flow["revision"]})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def start(client, version, priority="critical", key=None):
    payload = {"input": {"ticket": "Synthetic test ticket", "priority": priority}, "idempotency_key": key or str(uuid4())}
    response = client.post(f"{BASE}/versions/{version}/runs", json=payload)
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def get_run(client, run_id):
    response = client.get(f"{BASE}/runs/{run_id}")
    assert response.status_code == 200, response.text
    return response.json()


def tick(db, engine, run_id, limit=50):
    async def process():
        with db.connect(autocommit=True) as connection:
            for _ in range(limit):
                await engine.tick(connection)
                status = connection.execute("SELECT status FROM runs WHERE id=%s", (run_id,)).fetchone()["status"]
                if status in TERMINAL or status == "waiting_approval":
                    return status
    return asyncio.run(process())


def answer(client, run, decision="approved", sha=None):
    item = run["approvals"][-1]
    return client.post(f"{BASE}/approvals/{item['id']}/decide",
                       json={"decision": decision, "payload_hash": sha or item["payload_hash"]})


def test_auth_authorization_and_validation(system):
    database, engine, client = system
    instance = build_app(engine.settings)
    with TestClient(instance) as stranger:
        assert stranger.get(f"{BASE}/workflows").status_code == 401
        assert stranger.post(f"{BASE}/session", json={"key": "bad"}).status_code == 401
        assert stranger.post(f"{BASE}/session", json={"key": KEY}, headers={"Origin": "http://example.test"}).status_code == 403
        stranger.post(f"{BASE}/session", json={"key": KEY})
        assert stranger.post(f"{BASE}/workflows", json={"name": "Legacy"}).status_code == 403
        assert client.post(f"{BASE}/workflows", json={"name": "x", "role": "admin"}).status_code == 422
        assert client.post(f"{BASE}/workflows", json={"name": "x" * 270000}).status_code == 413
        forged_other = "a" * 43
        with database.connect() as connection:
            connection.execute("INSERT INTO sessions VALUES (%s,%s,now()+interval '1 day')",
                               (token_hash(forged_other), uuid4()))
        stranger.cookies.set(COOKIE, forged_other)
        flow = create(client)
        version_id = publish(client, flow)
        run_id = start(client, version_id)
        for url in (f"/workflows/{flow['id']}", f"/versions/{version_id}", f"/runs/{run_id}", f"/runs/{run_id}/events"):
            assert stranger.get(f"{BASE}{url}").status_code == 404
        assert stranger.post(f"{BASE}/runs/{run_id}/cancel", json={}, headers={"Origin": ORIGIN}).status_code == 404
        assert client.post(f"{BASE}/runs/{run_id}/cancel", json={}).status_code == 200


def test_save_publish_and_run_frozen_version(system):
    database, engine, client = system
    flow = create(client)
    published = publish(client, flow)
    assert publish(client, flow) == published
    flow["draft"]["nodes"][1]["config"]["template"]["summary"] = "New draft"
    assert save(client, flow).status_code == 200
    assert save(client, flow).status_code == 409
    assert client.post(f"{BASE}/workflows/{flow['id']}/publish", json={"revision": 0}).status_code == 409
    new_flow = workflow(client, flow["id"])
    assert publish(client, new_flow) != published
    draft = new_flow["draft"]
    draft["edges"].append({"id": "cycle", "source": "output", "target": "input"})
    assert save(client, new_flow, draft).status_code == 200
    rejected = client.post(f"{BASE}/workflows/{flow['id']}/publish", json={"revision": 2})
    assert rejected.status_code == 422
    assert any("ciclo" in message for message in rejected.json()["details"])
    run_id = start(client, published, "normal")
    assert tick(database, engine, run_id) == "succeeded"
    run = get_run(client, run_id)
    assert run["result"]["summary"] == "Synthetic test ticket"
    assert any(item["node_id"] == "review" and item["status"] == "skipped" for item in run["attempts"])


@pytest.mark.parametrize("choice,status", [("approved", "succeeded"), ("rejected", "failed")])
def test_approval_bound_to_payload_and_state(system, choice, status):
    database, engine, client = system
    version = publish(client, create(client))
    run_id = start(client, version)
    assert tick(database, engine, run_id) == "waiting_approval"
    run = get_run(client, run_id)
    assert run["result"] is None
    assert answer(client, run, sha="0" * 64).status_code == 409
    assert answer(client, run, choice).status_code == 200
    assert answer(client, run, choice).status_code == 409
    assert tick(database, engine, run_id) == status
    result = get_run(client, run_id)
    assert bool(result["artifacts"]) == (choice == "approved")
    events = client.get(f"{BASE}/runs/{run_id}/events").json()
    assert [item["seq"] for item in events] == list(range(1, result["event_seq"] + 1))
    assert events[-1]["type"] == f"run.{status}"


def test_cancel_and_expired_approval(system):
    database, engine, client = system
    version = publish(client, create(client))
    run_id = start(client, version)
    assert tick(database, engine, run_id) == "waiting_approval"
    run = get_run(client, run_id)
    assert client.post(f"{BASE}/runs/{run_id}/cancel", json={}).json()["status"] == "cancelled"
    assert answer(client, run).status_code == 409
    assert get_run(client, run_id)["artifacts"] == []
    second = start(client, version)
    assert tick(database, engine, second) == "waiting_approval"
    with database.connect() as connection:
        connection.execute("UPDATE approvals SET expires_at=now()-interval '1 minute' WHERE run_id=%s", (second,))
    assert answer(client, get_run(client, second)).status_code == 409
    assert tick(database, engine, second) == "failed"
    assert get_run(client, second)["error_code"] == "APPROVAL_EXPIRED"


def test_concurrent_idempotency_and_purge(system):
    database, engine, client = system
    version = publish(client, create(client))
    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = set(pool.map(lambda _: start(client, version, "normal", key), range(4)))
    assert len(ids) == 1
    run_id = ids.pop()
    conflict = client.post(f"{BASE}/versions/{version}/runs", json={"input": {}, "idempotency_key": key})
    assert conflict.status_code == 409
    assert client.delete(f"{BASE}/runs/{run_id}").status_code == 409
    assert tick(database, engine, run_id) == "succeeded"
    assert client.delete(f"{BASE}/runs/{run_id}").status_code == 200
    with database.connect() as connection:
        for table in ("artifacts", "node_runs", "run_events", "approvals"):
            assert not connection.execute(sql.SQL("SELECT 1 FROM {} WHERE run_id=%s").format(sql.Identifier(table)), (run_id,)).fetchone()


@pytest.mark.parametrize("transient,attempts", [(True, 3), (False, 1)])
def test_retry_budget(system, monkeypatch, transient, attempts):
    database, engine, client = system
    run_id = start(client, publish(client, create(client, "support_ai")), "normal")

    async def fail(*args):
        raise NodeError("MODEL_TIMEOUT" if transient else "MODEL_SCHEMA_MISMATCH", transient=transient)

    monkeypatch.setattr(engine.ollama, "chat", fail)
    for _ in range(attempts):
        tick(database, engine, run_id, limit=3)
        with database.connect() as connection:
            connection.execute("UPDATE runs SET available_at=now() WHERE id=%s", (run_id,))
    assert get_run(client, run_id)["status"] == "failed"
    assert len([a for a in get_run(client, run_id)["attempts"] if a["node_id"] == "classify"]) == attempts


def test_cancel_cooperatively_during_model_call(system, monkeypatch):
    database, engine, client = system
    run_id = start(client, publish(client, create(client, "support_ai")), "normal")

    async def run_and_cancel():
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def generate(*args):
            started.set()
            try:
                await asyncio.sleep(30)
            finally:
                stopped.set()

        monkeypatch.setattr(engine.ollama, "chat", generate)
        with database.connect(autocommit=True) as connection:
            assert await engine.tick(connection)  # Trigger.
            task = asyncio.create_task(engine.tick(connection))
            await asyncio.wait_for(started.wait(), timeout=3)
            response = await asyncio.to_thread(client.post, f"{BASE}/runs/{run_id}/cancel", json={})
            assert response.json()["cancel_requested"]
            await asyncio.wait_for(task, timeout=3)
            assert stopped.is_set()

    asyncio.run(run_and_cancel())
    run = get_run(client, run_id)
    assert run["status"] == "cancelled"
    assert [item["node_id"] for item in run["attempts"]] == ["input", "classify"]


@pytest.mark.parametrize("_trial", range(20))
def test_lease_recovery_restarts_replay_safe_work(system, _trial):
    database, engine, client = system
    run_id = start(client, publish(client, create(client)), "normal")
    with database.connect(autocommit=True) as connection:
        step = engine.claim(connection)
        assert str(step.run["id"]) == run_id and step.node.id == "input"
        connection.execute("UPDATE runs SET lease_until=now()-interval '1 second' WHERE id=%s", (run_id,))
    assert tick(database, Engine(database, engine.settings), run_id) == "succeeded"
    input_attempts = [item for item in get_run(client, run_id)["attempts"] if item["node_id"] == "input"]
    assert [item["status"] for item in input_attempts] == ["failed", "succeeded"]


def http_flow(client, alias="case"):
    flow = create(client)
    draft = flow["draft"]
    draft["nodes"].append({"id": "send", "type": "http", "label": "Send receipt",
                          "position": {"x": 5, "y": 5}, "config": {"connector": alias}})
    draft["edges"][-1]["target"] = "send"
    draft["edges"].append({"id": "send_out", "source": "send", "target": "output"})
    assert save(client, flow, draft).status_code == 200
    return workflow(client, flow["id"])


def test_effect_approval_replay_and_ambiguous_restart(system, monkeypatch):
    database, engine, client = system
    forbidden = http_flow(client, "unregistered")
    assert client.post(f"{BASE}/workflows/{forbidden['id']}/publish", json={"revision": 1}).status_code == 422
    version = publish(client, http_flow(client))
    calls = set()

    async def receiver(url, payload, key, token):
        assert url == "https://receiver.example.test/intake"
        assert key not in calls
        calls.add(key)
        return {"status": 200, "idempotency_key": key}

    monkeypatch.setattr("agentflow.engine.send_http", receiver)
    first = start(client, version)
    assert tick(database, engine, first) == "waiting_approval"
    assert not calls
    assert answer(client, get_run(client, first)).status_code == 200
    assert tick(database, engine, first) == "succeeded"
    replay_key = str(uuid4())
    replay = client.post(f"{BASE}/runs/{first}/retry", json={"idempotency_key": replay_key}).json()["run_id"]
    assert tick(database, engine, replay) == "waiting_approval"
    assert answer(client, get_run(client, replay)).status_code == 200
    assert tick(database, engine, replay) == "succeeded"
    assert len(calls) == 1
    assert get_run(client, replay)["origin_id"] == first
    second = start(client, version)
    assert tick(database, engine, second) == "waiting_approval"
    assert answer(client, get_run(client, second)).status_code == 200
    with database.connect(autocommit=True) as connection:
        step = engine.claim(connection)
        assert step.node.id == "send"
        connection.execute("UPDATE runs SET lease_until=now()-interval '1 second' WHERE id=%s", (second,))
    assert tick(database, Engine(database, engine.settings), second) == "unknown"
    assert client.post(f"{BASE}/runs/{second}/retry", json={"idempotency_key": str(uuid4())}).status_code == 409
    assert len(calls) == 1
