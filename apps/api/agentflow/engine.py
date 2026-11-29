import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from .contracts import Graph
from .database import append_event, finish_run, jsonb
from .graph import MISSING, bounded_json, digest, predicate, render, select, topology
from .integrations import NodeError, OllamaProvider, cipher, connector_url, send_http


logger = logging.getLogger(__name__)
LEASE_SECONDS = 8
BUDGET_SECONDS = 600
PROGRESS_CHARS = 4000
RUN_AGE_SQL = "EXTRACT(EPOCH FROM (now()-started_at))-pause_seconds"


@dataclass
class Step:
    run: dict
    node: Any
    value: Any
    attempt: int
    lease: Any
    effect: dict | None = field(default=None, repr=False)
    # Live generation preview for SSE. Kept out of logs and cleared when the node settles.
    progress: dict | None = field(default=None, repr=False)
    progress_sent: int = 0


@dataclass
class Outcome:
    value: Any
    branch: bool | None = None
    metrics: dict = field(default_factory=dict)


def payload_for(step, node, settings):
    alias = node.config["connector"]
    return {"node_id": node.id, "connector": alias, "destination": connector_url(settings, alias),
            "method": "POST", "credential_id": node.config["credential_id"], "payload": step.value}


class WrongSlot(Exception):
    """The run's next node belongs to the other worker slot kind. The claim transaction is rolled back."""

    def __init__(self, run_id, lane):
        super().__init__(str(run_id))
        self.run_id = run_id
        self.lane = lane


def slot_accepts(slot, node_type):
    # "llm" slots only run model nodes; "cpu" slots run everything else; "any" (tests, single slot) runs all.
    return slot == "any" or (node_type == "llm") == (slot == "llm")


def active_source(edge, latest):
    parent = latest.get(edge.source)
    return parent and parent["status"] == "succeeded" and (
        edge.branch is None or parent["branch"] == (edge.branch == "true")
    )


class Engine:
    def __init__(self, database, settings):
        self.database = database
        self.settings = settings
        self.ollama = OllamaProvider(settings)

    def expire_approval(self, db):
        expired = db.execute(
            """SELECT a.id,a.run_id,a.node_id,a.attempt FROM approvals a JOIN runs r ON r.id=a.run_id
               WHERE a.status='pending' AND a.expires_at<=now() AND r.status='waiting_approval'
               ORDER BY a.expires_at LIMIT 1 FOR UPDATE OF r SKIP LOCKED"""
        ).fetchone()
        if expired:
            db.execute("UPDATE approvals SET status='expired',decided_at=now() WHERE id=%s", (expired["id"],))
            db.execute(
                """UPDATE node_runs SET status='failed',error_code='APPROVAL_EXPIRED',finished_at=now()
                   WHERE run_id=%s AND node_id=%s AND attempt=%s""",
                (expired["run_id"], expired["node_id"], expired["attempt"]),
            )
            append_event(db, expired["run_id"], "approval.expired", expired["node_id"], expired["attempt"])
            finish_run(db, expired["run_id"], "failed", "APPROVAL_EXPIRED")

    def claim(self, db, slot="any"):
        # A run is claimed by at most one slot at a time (row lock, then lease). Runs whose next node needs the
        # other slot kind are skipped; the queue is bounded by MAX_ACTIVE_RUNS, so the scan is bounded too.
        # The lane hint keeps other lanes from locking (and so hiding) a run they cannot execute. It is cleared
        # whenever the run is queued again, because the next node may then belong to another lane.
        skipped = []
        for _ in range(self.settings.active_limit + 1):
            with db.transaction():
                try:
                    return self._claim(db, slot, skipped)
                except WrongSlot as other:
                    skipped.append(other.run_id)
                    db.execute("UPDATE runs SET lane=%s WHERE id=%s", (other.lane, other.run_id))
        return None

    def _claim(self, db, slot, skipped):
        with db.transaction():
            self.expire_approval(db)
            run = db.execute(
                f"""SELECT *, ({RUN_AGE_SQL}) AS active_seconds FROM runs
                    WHERE available_at<=now() AND (status='queued' OR (status='running' AND lease_until<=now()))
                    AND NOT (id = ANY(%s::uuid[])) AND (%s = 'any' OR lane IS NULL OR lane = %s)
                    ORDER BY available_at,created_at LIMIT 1 FOR UPDATE SKIP LOCKED""", (skipped, slot, slot),
            ).fetchone()
            if not run:
                return None
            run_id = run["id"]
            graph = Graph.model_validate(db.execute("SELECT graph FROM versions WHERE id=%s", (run["version_id"],)).fetchone()["graph"])
            plan = topology(graph)
            latest = {
                row["node_id"]: row for row in db.execute(
                    "SELECT DISTINCT ON (node_id) * FROM node_runs WHERE run_id=%s ORDER BY node_id,attempt DESC", (run_id,),
                )
            }
            if run["status"] == "running" and self.recover(db, run, latest):
                return None
            if run["cancel_requested"]:
                finish_run(db, run_id, "cancelled")
                return None
            if (run["active_seconds"] or 0) >= BUDGET_SECONDS:
                finish_run(db, run_id, "failed", "RUN_TIME_LIMIT")
                return None
            if not run["started_at"]:
                db.execute("UPDATE runs SET started_at=now() WHERE id=%s", (run_id,))
                append_event(db, run_id, "run.started")
            for node_id in plan.order:
                prior = latest.get(node_id)
                if prior and prior["status"] in {"succeeded", "skipped"}:
                    continue
                inputs = plan.incoming[node_id]
                active = {edge.source: latest[edge.source]["output"] for edge in inputs if active_source(edge, latest)}
                if inputs and not active:
                    db.execute("INSERT INTO node_runs(run_id,node_id,attempt,status,finished_at) VALUES (%s,%s,1,'skipped',now())",
                               (run_id, node_id))
                    latest[node_id] = {"status": "skipped"}
                    append_event(db, run_id, "node.skipped", node_id, 1)
                    continue
                if not slot_accepts(slot, plan.nodes[node_id].type):
                    raise WrongSlot(run_id, "llm" if plan.nodes[node_id].type == "llm" else "cpu")
                value = run["input"] if not inputs else next(iter(active.values())) if len(active) == 1 else active
                step = Step(run, plan.nodes[node_id], value, 1 if not prior else prior["attempt"] + 1, uuid4())
                db.execute("INSERT INTO node_runs(run_id,node_id,attempt,status) VALUES (%s,%s,%s,'running')",
                           (run_id, node_id, step.attempt))
                append_event(db, run_id, "node.started", node_id, step.attempt)
                if step.node.type == "approval":
                    self.pause(db, step, plan)
                    return None
                db.execute(
                    """UPDATE runs SET status='running',lease_token=%s,lease_until=now()+make_interval(secs=>%s)
                       WHERE id=%s""", (step.lease, LEASE_SECONDS, run_id),
                )
                if step.node.type == "http":
                    try:
                        self.prepare_effect(db, step, inputs[0].source)
                    except NodeError as exc:
                        self.settle(db, step, error=exc)
                        return None
                return step
            outputs = {
                key: latest[key]["output"] for key in plan.order
                if plan.nodes[key].type == "output" and latest.get(key, {}).get("status") == "succeeded"
            }
            finish_run(db, run_id, "succeeded", result=next(iter(outputs.values())) if len(outputs) == 1 else outputs)
            return None

    def recover(self, db, run, latest):
        for node_id, attempt in latest.items():
            if attempt["status"] != "running":
                continue
            intent = db.execute(
                """UPDATE effects SET status='unknown' WHERE root_id=%s AND node_id=%s AND status='sending'
                   RETURNING node_id""", (run["root_id"], node_id),
            ).fetchone()
            status = "unknown" if intent else "cancelled" if run["cancel_requested"] else "failed"
            code = "EFFECT_UNCONFIRMED" if intent else "WORKER_LEASE_EXPIRED"
            db.execute(
                """UPDATE node_runs SET status=%s,error_code=%s,finished_at=now()
                   WHERE run_id=%s AND node_id=%s AND attempt=%s""",
                (status, code, run["id"], node_id, attempt["attempt"]),
            )
            append_event(db, run["id"], "node.interrupted", node_id, attempt["attempt"], code=code)
            if intent or run["cancel_requested"] or attempt["attempt"] >= 3:
                finish_run(db, run["id"], status, code)
                return True
            append_event(db, run["id"], "node.retry_scheduled", node_id, attempt["attempt"], code=code)
            latest[node_id] = dict(attempt, status=status)
        return False

    def pause(self, db, step, plan):
        config = step.node.config
        try:
            effects = [payload_for(step, plan.nodes[edge.target], self.settings)
                       for edge in plan.outgoing[step.node.id] if plan.nodes[edge.target].type == "http"]
            review = {"payload": step.value, "effects": [
                {key: value for key, value in effect.items() if key != "payload"} for effect in effects
            ], "message": config["message"]}
            bounded_json(review, 2 * 64 * 1024)
        except (NodeError, ValueError) as exc:
            self.settle(db, step, error=exc if isinstance(exc, NodeError) else NodeError("PAYLOAD_TOO_LARGE"))
            return
        run_id = step.run["id"]
        db.execute(
            """UPDATE node_runs SET status='waiting_approval' WHERE run_id=%s AND node_id=%s AND attempt=%s""",
            (run_id, step.node.id, step.attempt),
        )
        db.execute(
            """INSERT INTO approvals(id,run_id,node_id,attempt,status,review,payload_hash,expires_at)
               VALUES (%s,%s,%s,%s,'pending',%s,%s,now()+make_interval(mins=>%s))""",
            (uuid4(), run_id, step.node.id, step.attempt, jsonb(review), digest(review), config["expires_minutes"]),
        )
        db.execute(
            "UPDATE runs SET status='waiting_approval',paused_at=now(),lease_token=NULL,lease_until=NULL WHERE id=%s",
            (run_id,),
        )
        append_event(db, run_id, "approval.requested", step.node.id, step.attempt)

    def prepare_effect(self, db, step, approval_node):
        effect = payload_for(step, step.node, self.settings)
        target = {key: value for key, value in effect.items() if key != "payload"}
        approval = db.execute(
            """SELECT review,payload_hash FROM approvals WHERE run_id=%s AND node_id=%s
               AND status='approved' AND expires_at>clock_timestamp()""", (step.run["id"], approval_node),
        ).fetchone()
        if not approval or digest(approval["review"]) != approval["payload_hash"] or (
            target not in approval["review"]["effects"] or digest(step.value) != digest(approval["review"]["payload"])
        ):
            raise NodeError("APPROVAL_REQUIRED")
        root_id = step.run["root_id"]
        effect_hash = digest(effect)
        params = (root_id, step.node.id)
        prior = db.execute("SELECT * FROM effects WHERE root_id=%s AND node_id=%s", params).fetchone()
        if prior:
            if prior["payload_hash"] != effect_hash:
                raise NodeError("EFFECT_PAYLOAD_CHANGED")
            if prior["status"] != "succeeded":
                raise NodeError("EFFECT_UNCONFIRMED", unknown=True)
            step.effect = {"cached": prior["result"]}
            return
        token = None
        if effect["credential_id"]:
            credential = db.execute(
                """SELECT encrypted_value FROM credential_refs WHERE id=%s AND owner_id=%s AND connector=%s
                   AND destination=%s""",
                (effect["credential_id"], step.run["owner_id"], effect["connector"], effect["destination"]),
            ).fetchone()
            if not credential:
                raise NodeError("CREDENTIAL_NOT_FOUND")
            from cryptography.fernet import InvalidToken
            try:
                token = cipher(self.settings.access_key).decrypt(credential["encrypted_value"]).decode()
            except InvalidToken as exc:
                raise NodeError("CREDENTIAL_UNAVAILABLE") from exc
        db.execute("INSERT INTO effects(root_id,node_id,payload_hash,status) VALUES (%s,%s,%s,'sending')",
                   (*params, effect_hash))
        append_event(db, step.run["id"], "effect.intent_recorded", step.node.id, step.attempt)
        step.effect = {"url": effect["destination"], "key": digest([str(root_id), step.node.id]), "token": token}

    async def execute(self, step):
        node, value = step.node, step.value
        kind, config = node.type, node.config
        if kind == "llm":
            def report(text, tokens):
                step.progress = {"node_id": node.id, "attempt": step.attempt, "tokens": tokens,
                                 "text": text[-PROGRESS_CHARS:]}

            value, metrics = await self.ollama.chat(config, value, report)
            return Outcome(value, metrics=metrics)
        if kind == "condition":
            return Outcome(value, branch=predicate(value, config))
        if kind == "http":
            effect = step.effect
            if "cached" in effect:
                return Outcome(effect["cached"], metrics={"reused": True})
            return Outcome(await send_http(effect["url"], value, effect["key"], effect["token"]))
        if kind == "transform" and config["operation"] == "template":
            value = render(config["template"], step.run["input"], value)
        elif kind in {"transform", "output"}:
            value = select(value, config["path"])
            if value is MISSING:
                raise ValueError("Reference does not exist")
        return Outcome(value)

    def settle(self, db, step, outcome=None, error=None, interrupted=None):
        run_id, node_id, attempt = step.run["id"], step.node.id, step.attempt
        if step.progress:
            db.execute("UPDATE runs SET progress=NULL WHERE id=%s", (run_id,))
        external = step.effect is not None and "cached" not in step.effect
        if external:
            unknown = interrupted or (error and error.unknown)
            params = (step.run["root_id"], node_id)
            if outcome:
                db.execute("UPDATE effects SET status='succeeded',result=%s WHERE root_id=%s AND node_id=%s",
                           (jsonb(outcome.value), *params))
            elif unknown:
                db.execute("UPDATE effects SET status='unknown' WHERE root_id=%s AND node_id=%s", params)
                error = NodeError("EFFECT_UNCONFIRMED", unknown=True)
            else:
                db.execute("DELETE FROM effects WHERE root_id=%s AND node_id=%s AND status='sending'", params)
        status = "succeeded" if outcome else "unknown" if error and error.unknown else "cancelled" if interrupted == "cancelled" else "failed"
        code = error.code if error else None
        db.execute(
            """UPDATE node_runs SET status=%s,output=%s,branch=%s,error_code=%s,finished_at=now()
               WHERE run_id=%s AND node_id=%s AND attempt=%s""",
            (status, jsonb(outcome.value if outcome else None), outcome.branch if outcome else None, code, run_id, node_id, attempt),
        )
        append_event(db, run_id, f"node.{status}", node_id, attempt, code=code, **(outcome.metrics if outcome else {}))
        if outcome and step.node.type == "output":
            db.execute("INSERT INTO artifacts(run_id,node_id,attempt,payload,sha256) VALUES (%s,%s,%s,%s,%s)",
                       (run_id, node_id, attempt, jsonb(outcome.value), digest(outcome.value)))
        if status == "unknown":
            finish_run(db, run_id, "unknown", code)
        elif interrupted:
            finish_run(db, run_id, interrupted, code)
        elif error and (not error.transient or attempt >= 3):
            finish_run(db, run_id, "failed", code)
        else:
            delay = 2 ** (attempt - 1) if error else 0
            db.execute(
                """UPDATE runs SET status='queued',available_at=now()+make_interval(secs=>%s),
                   lease_token=NULL,lease_until=NULL,lane=NULL WHERE id=%s""", (delay, run_id),
            )
            if error:
                append_event(db, run_id, "node.retry_scheduled", node_id, attempt, delay_seconds=delay, code=code)

    def control(self, db, step, renew=False):
        query = f"""SELECT cancel_requested, ({RUN_AGE_SQL}) AS active FROM runs
                    WHERE id=%s AND lease_token=%s AND lease_until>clock_timestamp() FOR UPDATE"""
        result = db.execute(query, (step.run["id"], step.lease)).fetchone()
        if not result:
            return "lost", None
        if result["cancel_requested"]:
            return "cancelled", None
        if result["active"] >= BUDGET_SECONDS:
            return "failed", NodeError("RUN_TIME_LIMIT")
        if renew:
            db.execute("UPDATE runs SET lease_until=now()+make_interval(secs=>%s) WHERE id=%s",
                       (LEASE_SECONDS, step.run["id"]))
            progress = step.progress
            if progress and progress["tokens"] != step.progress_sent:
                step.progress_sent = progress["tokens"]
                db.execute("UPDATE runs SET progress=%s WHERE id=%s", (jsonb(progress), step.run["id"]))
        return None, None

    async def process(self, db, step):
        # Check again after the intent transaction commits, before starting any network I/O.
        with db.transaction():
            interrupted, error = self.control(db, step)
            if interrupted:
                if interrupted != "lost":
                    self.settle(db, step, error=error, interrupted=interrupted)
                return
        task = asyncio.create_task(self.execute(step))
        outcome = error = None
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.2 if step.node.type == "llm" else 0.5)
                if task.done():
                    break
                with db.transaction():
                    interrupted, error = self.control(db, step, renew=True)
                    if interrupted:
                        if interrupted != "lost":
                            self.settle(db, step, error=error, interrupted=interrupted)
                        return
            try:
                outcome = task.result()
                bounded_json(outcome.value)
            except NodeError as exc:
                outcome, error = None, exc
            except (ValueError, RecursionError):
                outcome, error = None, NodeError("INVALID_NODE_VALUE", unknown=step.effect is not None)
            except Exception as exc:
                logger.error("node_internal_error run=%s node=%s type=%s", step.run["id"], step.node.id, type(exc).__name__)
                outcome, error = None, NodeError("NODE_INTERNAL_ERROR", unknown=step.effect is not None)
            with db.transaction():
                interrupted, control_error = self.control(db, step)
                if interrupted != "lost":
                    self.settle(db, step, outcome=outcome if not interrupted or step.effect else None,
                                error=control_error or error, interrupted=interrupted)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def tick(self, db, slot="any"):
        step = self.claim(db, slot)
        if step:
            await self.process(db, step)
        return step is not None
