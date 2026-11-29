"""Version archiving, verifiable deletion, effect reconciliation and live LLM progress."""
import asyncio
import json
from uuid import uuid4

from psycopg import sql

from agentflow.engine import Engine
from test_agentflow import BASE, answer, create, database, get_run, http_flow, publish, save, start, system, tick, workflow

__all__ = ["database", "system"]  # Shared fixtures.


def unknown_run(database, engine, client, version):
    run_id = start(client, version)
    assert tick(database, engine, run_id) == "waiting_approval"
    assert answer(client, get_run(client, run_id)).status_code == 200
    with database.connect(autocommit=True) as connection:
        step = engine.claim(connection)
        assert step.node.id == "send"
        connection.execute("UPDATE runs SET lease_until=now()-interval '1 second' WHERE id=%s", (run_id,))
    assert tick(database, Engine(database, engine.settings), run_id) == "unknown"
    return run_id


def reconcile(client, run_id, outcome):
    return client.post(f"{BASE}/runs/{run_id}/reconcile", json={"outcome": outcome})


def replay(client, run_id):
    return client.post(f"{BASE}/runs/{run_id}/retry", json={"idempotency_key": str(uuid4())})


def receiver_double(monkeypatch):
    calls = []

    async def receiver(url, payload, key, token):
        calls.append(key)
        return {"status": 200, "idempotency_key": key}

    monkeypatch.setattr("agentflow.engine.send_http", receiver)
    return calls


def test_reconcile_unknown_effect(system, monkeypatch):
    database, engine, client = system
    version = publish(client, http_flow(client))
    calls = receiver_double(monkeypatch)

    delivered = unknown_run(database, engine, client, version)
    detail = get_run(client, delivered)
    assert detail["effects"][0]["status"] == "unknown" and len(detail["effects"][0]["idempotency_key"]) == 64
    assert client.delete(f"{BASE}/runs/{delivered}").status_code == 409
    assert reconcile(client, delivered, "maybe").status_code == 422
    assert reconcile(client, delivered, "delivered").json()["status"] == "queued"
    assert reconcile(client, delivered, "delivered").status_code == 409
    assert tick(database, engine, delivered) == "succeeded"
    run = get_run(client, delivered)
    assert run["result"]["status"] == "reconciled" and run["artifacts"] and not calls
    assert run["effects"][0]["status"] == "succeeded" and run["effects"][0]["reconciled_at"]
    events = [item["type"] for item in client.get(f"{BASE}/runs/{delivered}/events").json()]
    assert events[-4:] == ["effect.reconciled", "node.started", "node.succeeded", "run.succeeded"]
    # The confirmed receipt is reused on replay: no second delivery.
    again = replay(client, delivered).json()["run_id"]
    assert tick(database, engine, again) == "waiting_approval"
    assert answer(client, get_run(client, again)).status_code == 200
    assert tick(database, engine, again) == "succeeded" and not calls

    lost = unknown_run(database, engine, client, version)
    assert replay(client, lost).status_code == 409
    assert reconcile(client, lost, "not_delivered").json()["status"] == "failed"
    assert get_run(client, lost)["error_code"] == "EFFECT_NOT_DELIVERED"
    resend = replay(client, lost).json()["run_id"]
    assert tick(database, engine, resend) == "waiting_approval"
    assert answer(client, get_run(client, resend)).status_code == 200
    assert tick(database, engine, resend) == "succeeded"
    assert len(calls) == 1
    assert reconcile(client, resend, "delivered").status_code == 409


def test_shared_intent_reconciliation_must_agree(system, monkeypatch):
    database, engine, client = system
    version = publish(client, http_flow(client))
    receiver_double(monkeypatch)
    first = unknown_run(database, engine, client, version)
    # Simulate a replay of the same root that was admitted while the intent was still unresolved.
    with database.connect() as connection:
        connection.execute("UPDATE runs SET status='failed' WHERE id=%s", (first,))
    sibling = replay(client, first).json()["run_id"]
    with database.connect() as connection:
        connection.execute("UPDATE runs SET status='unknown' WHERE id=%s", (first,))
    assert tick(database, engine, sibling) == "waiting_approval"
    assert answer(client, get_run(client, sibling)).status_code == 200
    assert tick(database, engine, sibling) == "unknown"
    assert reconcile(client, sibling, "delivered").status_code == 200
    conflict = reconcile(client, first, "not_delivered")
    assert conflict.status_code == 409 and conflict.json()["code"] == "RECONCILIATION_CONFLICT"
    assert reconcile(client, first, "delivered").status_code == 200
    for run_id in (first, sibling):
        assert tick(database, engine, run_id) == "succeeded"


def test_archived_version_refuses_runs(system):
    database, engine, client = system
    flow = create(client)
    version = publish(client, flow)
    done = start(client, version, "normal")
    assert tick(database, engine, done) == "succeeded"
    archived = client.post(f"{BASE}/versions/{version}/archive", json={})
    assert archived.status_code == 200 and archived.json()["archived_at"]
    assert client.post(f"{BASE}/versions/{version}/archive", json={}).json()["archived_at"] == archived.json()["archived_at"]
    refused = client.post(f"{BASE}/versions/{version}/runs", json={"input": {}, "idempotency_key": str(uuid4())})
    assert refused.status_code == 409 and refused.json()["code"] == "VERSION_ARCHIVED"
    assert replay(client, done).status_code == 409
    republish = client.post(f"{BASE}/workflows/{flow['id']}/publish", json={"revision": flow["revision"]})
    assert republish.status_code == 409 and republish.json()["code"] == "VERSION_ARCHIVED"
    assert get_run(client, done)["status"] == "succeeded"
    assert workflow(client, flow["id"])["versions"][0]["archived_at"]
    listed = {item["id"]: item for item in client.get(f"{BASE}/workflows").json()}
    assert listed[flow["id"]]["version"] is None
    assert save(client, workflow(client, flow["id"])).status_code == 200
    assert publish(client, workflow(client, flow["id"])) != version
    assert client.post(f"{BASE}/versions/{uuid4()}/archive", json={}).status_code == 404


def test_delete_workflow_and_credential(system):
    database, engine, client = system
    flow = create(client)
    version = publish(client, flow)
    finished = start(client, version, "normal")
    assert tick(database, engine, finished) == "succeeded"
    replayed = replay(client, finished).json()["run_id"]
    assert tick(database, engine, replayed) == "succeeded"
    waiting = start(client, version)
    assert tick(database, engine, waiting) == "waiting_approval"
    blocked = client.delete(f"{BASE}/workflows/{flow['id']}")
    assert blocked.status_code == 409 and blocked.json()["code"] == "WORKFLOW_PROTECTED"
    assert client.post(f"{BASE}/runs/{waiting}/cancel", json={}).json()["status"] == "cancelled"
    assert client.delete(f"{BASE}/workflows/{flow['id']}").json() == {"deleted": True, "runs": 3}
    assert client.get(f"{BASE}/workflows/{flow['id']}").status_code == 404
    assert client.delete(f"{BASE}/workflows/{flow['id']}").status_code == 404
    with database.connect() as connection:
        assert not connection.execute("SELECT 1 FROM versions WHERE workflow_id=%s", (flow["id"],)).fetchone()
        ids = [finished, replayed, waiting]
        for table, column in (("runs", "id"), ("node_runs", "run_id"), ("run_events", "run_id"),
                              ("approvals", "run_id"), ("artifacts", "run_id"), ("effects", "root_id")):
            query = sql.SQL("SELECT 1 FROM {} WHERE {}::text = ANY(%s)").format(sql.Identifier(table), sql.Identifier(column))
            assert not connection.execute(query, (ids,)).fetchone(), table

    created = client.post(f"{BASE}/credentials", json={"name": "Receptor", "connector": "case", "token": "abc.def"})
    assert created.status_code == 201
    credential = created.json()["id"]
    assert client.delete(f"{BASE}/credentials/{credential}").json()["deleted"]
    assert client.delete(f"{BASE}/credentials/{credential}").status_code == 404
    assert all(item["id"] != credential for item in client.get(f"{BASE}/credentials").json())


def test_llm_progress_is_transient_and_streamed(system, monkeypatch):
    database, engine, client = system
    run_id = start(client, publish(client, create(client, "support_ai")), "normal")
    seen = []

    async def generate(config, value, report):
        report('{"priority":"nor', 3)
        await asyncio.sleep(1.2)
        with database.connect() as connection:
            seen.append(connection.execute("SELECT progress FROM runs WHERE id=%s", (run_id,)).fetchone()["progress"])
        report('{"priority":"normal","summary":"Ok"}', 9)
        return {"priority": "normal", "summary": "Ok"}, {"model": config["model"], "duration_ms": 1}

    monkeypatch.setattr(engine.ollama, "chat", generate)
    assert tick(database, engine, run_id) == "succeeded"
    assert seen == [{"node_id": "classify", "attempt": 1, "tokens": 3, "text": '{"priority":"nor'}]
    assert get_run(client, run_id)["progress"] is None

    with database.connect() as connection:
        connection.execute("""UPDATE runs SET progress='{"node_id":"classify","tokens":2,"text":"{"}' WHERE id=%s""", (run_id,))
    with client.stream("GET", f"{BASE}/runs/{run_id}/stream?after=99") as response:
        lines = []
        for line in response.iter_lines():
            lines.append(line)
            if line.startswith("data:"):
                break
    assert lines[0] == "event: progress"
    assert json.loads(lines[1].removeprefix("data: ")) == {"node_id": "classify", "tokens": 2, "text": "{"}


def test_encrypted_credential_reaches_receiver(system, monkeypatch):
    database, engine, client = system
    credential = client.post(f"{BASE}/credentials", json={"name": "Bearer", "connector": "case", "token": "s3cr3t.token"}).json()
    assert "token" not in credential and "encrypted_value" not in credential
    flow = http_flow(client)
    send = next(node for node in flow["draft"]["nodes"] if node["id"] == "send")
    send["config"]["credential_id"] = credential["id"]
    assert save(client, flow).status_code == 200
    tokens = []

    async def receiver(url, payload, key, token):
        tokens.append(token)
        return {"status": 200, "idempotency_key": key}

    monkeypatch.setattr("agentflow.engine.send_http", receiver)
    run_id = start(client, publish(client, workflow(client, flow["id"])))
    assert tick(database, engine, run_id) == "waiting_approval"
    assert answer(client, get_run(client, run_id)).status_code == 200
    assert tick(database, engine, run_id) == "succeeded"
    assert tokens == ["s3cr3t.token"]
    with database.connect() as connection:
        stored = connection.execute("SELECT encrypted_value FROM credential_refs WHERE id=%s", (credential["id"],)).fetchone()
    assert b"s3cr3t" not in bytes(stored["encrypted_value"])
