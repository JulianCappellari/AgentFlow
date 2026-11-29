import hmac
from uuid import uuid4

from .contracts import CONFIGS, Graph
from .database import TERMINAL, append_event, finish_run, jsonb
from .graph import MAX_GRAPH_BYTES, bounded_json, digest, validate_graph
from .integrations import NodeError, connector_url


class Problem(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(code)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found():
    return Problem(404, "NOT_FOUND", "No se encontró el recurso.")


def owned_workflow(connection, owner, workflow_id, lock=False):
    clause = "SELECT * FROM workflows WHERE id=%s AND owner_id=%s"
    row = connection.execute(clause + (" FOR UPDATE" if lock else ""), (workflow_id, owner)).fetchone()
    if not row:
        raise not_found()
    return row


def owned_run(connection, owner, run_id, lock=False):
    clause = "SELECT * FROM runs WHERE id=%s AND owner_id=%s"
    row = connection.execute(clause + (" FOR UPDATE" if lock else ""), (run_id, owner)).fetchone()
    if not row:
        raise not_found()
    return row


def check_revision(workflow, revision):
    if workflow["revision"] != revision:
        raise Problem(409, "DRAFT_CONFLICT", "El borrador cambió. Recargá el flujo antes de continuar.")


def check_json(value, limit=64 * 1024):
    try:
        bounded_json(value, limit)
    except (ValueError, RecursionError) as exc:
        raise Problem(422, "INVALID_JSON_VALUE", "El JSON contiene valores inválidos o supera el límite.") from exc


def validated_graph(connection, settings, owner, data):
    check_json(data, MAX_GRAPH_BYTES)
    graph = Graph.model_validate(data)
    errors = validate_graph(graph)
    if errors:
        return errors
    for node in graph.nodes:
        if node.type != "http":
            continue
        config = CONFIGS["http"].model_validate(node.config)
        try:
            url = connector_url(settings, config.connector)
        except NodeError:
            errors.append(f"{node.label}: el conector no está configurado.")
            continue
        if config.credential_id and not connection.execute(
            "SELECT 1 FROM credential_refs WHERE id=%s AND owner_id=%s AND connector=%s AND destination=%s",
            (config.credential_id, owner, config.connector, url),
        ).fetchone():
            errors.append(f"{node.label}: la credencial no corresponde al conector.")
    return errors


def publish(connection, settings, owner, workflow_id, revision):
    workflow = owned_workflow(connection, owner, workflow_id, lock=True)
    check_revision(workflow, revision)
    existing = connection.execute(
        "SELECT id, number, revision, published_at, archived_at FROM versions WHERE workflow_id=%s AND revision=%s",
        (workflow_id, revision),
    ).fetchone()
    if existing:
        if existing["archived_at"]:
            raise Problem(409, "VERSION_ARCHIVED",
                          "Esta revisión ya se publicó y luego se archivó. Modificá el borrador para publicar una versión nueva.")
        return existing
    errors = validated_graph(connection, settings, owner, workflow["draft"])
    if errors:
        raise Problem(422, "INVALID_GRAPH", "Corregí los errores del grafo.", errors)
    graph = Graph.model_validate(workflow["draft"])
    for node in graph.nodes:
        node.config = CONFIGS[node.type].model_validate(node.config).model_dump(mode="json", by_alias=True)
    return connection.execute(
        """INSERT INTO versions(id,workflow_id,number,revision,graph)
           VALUES (%s,%s,(SELECT COALESCE(MAX(number),0)+1 FROM versions WHERE workflow_id=%s),%s,%s)
           RETURNING id,number,revision,published_at,archived_at""",
        (uuid4(), workflow_id, workflow_id, revision, jsonb(graph.model_dump(mode="json"))),
    ).fetchone()


def enqueue(connection, settings, owner, version_id, value, key, parent=None):
    check_json(value)
    connection.execute("SELECT pg_advisory_xact_lock(801002)")
    # Serialize admission and key reuse. Replays also lock their parent against deletion.
    if parent:
        parent = owned_run(connection, owner, parent, lock=True)
        if parent["status"] not in TERMINAL or parent["status"] == "unknown":
            raise Problem(409, "NOT_REPLAYABLE", "Esta ejecución todavía no se puede reejecutar.")
        version_id, value = parent["version_id"], parent["input"]
    version = connection.execute(
        "SELECT v.archived_at FROM versions v JOIN workflows w ON w.id=v.workflow_id WHERE v.id=%s AND w.owner_id=%s",
        (version_id, owner),
    ).fetchone()
    if not version:
        raise not_found()
    prior = connection.execute(
        "SELECT id,status,version_id,input_hash,origin_id FROM runs WHERE owner_id=%s AND idempotency_key=%s",
        (owner, key),
    ).fetchone()
    payload_hash = digest(value)
    origin = parent["id"] if parent else None
    if prior:
        if (prior["version_id"], prior["input_hash"], prior["origin_id"]) != (version_id, payload_hash, origin):
            raise Problem(409, "IDEMPOTENCY_CONFLICT", "La clave de ejecución corresponde a otra operación.")
        return {"run_id": prior["id"], "status": prior["status"]}
    if version["archived_at"]:
        raise Problem(409, "VERSION_ARCHIVED", "La versión está archivada y no admite nuevas ejecuciones.")
    quota = connection.execute(
        """SELECT count(*) AS total, count(*) FILTER (WHERE status IN ('queued','running','waiting_approval')) AS active
           FROM runs WHERE owner_id=%s""", (owner,),
    ).fetchone()
    if quota["total"] >= settings.run_limit or quota["active"] >= settings.active_limit:
        raise Problem(429, "RUN_LIMIT", "Alcanzaste el límite de ejecuciones activas o guardadas.")
    run_id = uuid4()
    connection.execute(
        """INSERT INTO runs(id,version_id,owner_id,origin_id,root_id,idempotency_key,input,input_hash,status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'queued')""",
        (run_id, version_id, owner, origin, parent["root_id"] if parent else run_id, key, jsonb(value), payload_hash),
    )
    append_event(connection, run_id, "run.queued")
    return {"run_id": run_id, "status": "queued"}


def cancel(connection, owner, run_id):
    run = owned_run(connection, owner, run_id, lock=True)
    if run["status"] in TERMINAL or run["cancel_requested"]:
        return {"status": run["status"], "cancel_requested": run["cancel_requested"]}
    connection.execute("UPDATE runs SET cancel_requested=true WHERE id=%s", (run_id,))
    append_event(connection, run_id, "run.cancel_requested")
    if run["lease_token"] is None:
        connection.execute("UPDATE approvals SET status='cancelled' WHERE run_id=%s AND status='pending'", (run_id,))
        connection.execute(
            "UPDATE node_runs SET status='cancelled',finished_at=now() WHERE run_id=%s AND status='waiting_approval'",
            (run_id,),
        )
        finish_run(connection, run_id, "cancelled")
        return {"status": "cancelled", "cancel_requested": True}
    return {"status": run["status"], "cancel_requested": True}


def decide(connection, owner, approval_id, body):
    approval = connection.execute(
        """SELECT a.* FROM approvals a JOIN runs r ON r.id=a.run_id
           WHERE a.id=%s AND r.owner_id=%s""", (approval_id, owner),
    ).fetchone()
    if not approval:
        raise not_found()
    run = owned_run(connection, owner, approval["run_id"], lock=True)
    if run["status"] != "waiting_approval" or run["cancel_requested"]:
        raise Problem(409, "APPROVAL_CLOSED", "La aprobación ya no está pendiente.")
    if not hmac.compare_digest(body.payload_hash, approval["payload_hash"]):
        raise Problem(409, "APPROVAL_PAYLOAD_CHANGED", "La decisión no coincide con el payload revisado.")
    changed = connection.execute(
        """UPDATE approvals SET actor_id=%s,status=%s,decided_at=now()
           WHERE id=%s AND status='pending' AND expires_at>now() RETURNING id""",
        (owner, body.decision, approval_id),
    ).fetchone()
    if not changed:
        raise Problem(409, "APPROVAL_CLOSED", "La aprobación venció o ya se resolvió.")
    approved = body.decision == "approved"
    connection.execute(
        """UPDATE node_runs SET status=%s,output=%s,error_code=%s,finished_at=now()
           WHERE run_id=%s AND node_id=%s AND attempt=%s""",
        ("succeeded" if approved else "failed", jsonb(approval["review"]["payload"] if approved else None),
         None if approved else "APPROVAL_REJECTED", run["id"], approval["node_id"], approval["attempt"]),
    )
    append_event(connection, run["id"], f"approval.{body.decision}", approval["node_id"], approval["attempt"])
    if not approved:
        finish_run(connection, run["id"], "failed", "APPROVAL_REJECTED")
        return {"status": "failed"}
    connection.execute(
        """UPDATE runs SET status='queued',available_at=now(),lane=NULL,
           pause_seconds=pause_seconds+EXTRACT(EPOCH FROM (now()-paused_at)),paused_at=NULL WHERE id=%s""",
        (run["id"],),
    )
    return {"status": "queued"}


def archive_version(connection, owner, version_id):
    """WorkflowVersion: published -> archived. History is kept; new runs and replays are refused."""
    row = connection.execute(
        """SELECT v.id FROM versions v JOIN workflows w ON w.id=v.workflow_id
           WHERE v.id=%s AND w.owner_id=%s FOR UPDATE OF v""", (version_id, owner),
    ).fetchone()
    if not row:
        raise not_found()
    return connection.execute(
        """UPDATE versions SET archived_at=COALESCE(archived_at, now()) WHERE id=%s
           RETURNING id,number,revision,published_at,archived_at""", (version_id,),
    ).fetchone()


def delete_workflow(connection, owner, workflow_id):
    owned_workflow(connection, owner, workflow_id, lock=True)
    connection.execute("SELECT pg_advisory_xact_lock(801002)")  # Same lock as run admission.
    blocked = connection.execute(
        """SELECT 1 FROM runs r JOIN versions v ON v.id=r.version_id
           WHERE v.workflow_id=%s AND r.status IN ('queued','running','waiting_approval','unknown') LIMIT 1""",
        (workflow_id,),
    ).fetchone()
    if blocked:
        raise Problem(409, "WORKFLOW_PROTECTED",
                      "El flujo tiene ejecuciones activas o por reconciliar. Resolvelas antes de eliminarlo.")
    # Runs cascade to node runs, events, approvals, artifacts and effects. Replays stay inside one workflow,
    # so deleting every run of the workflow in one statement keeps the origin references consistent.
    removed = connection.execute(
        "DELETE FROM runs WHERE version_id IN (SELECT id FROM versions WHERE workflow_id=%s)", (workflow_id,),
    ).rowcount
    connection.execute("DELETE FROM versions WHERE workflow_id=%s", (workflow_id,))
    connection.execute("DELETE FROM workflows WHERE id=%s", (workflow_id,))
    return {"deleted": True, "runs": removed}


def reconcile(connection, owner, run_id, outcome):
    """Resolve an `unknown` run after the operator checked the receiver's records (RN-05).

    The effect intent is shared by every run of one root (original and replays), so a second run may find it
    already resolved. Its decision must then agree with the recorded one.
    """
    run = owned_run(connection, owner, run_id, lock=True)
    if run["status"] != "unknown":
        raise Problem(409, "NOT_RECONCILABLE", "Solo se reconcilian ejecuciones con resultado sin confirmar.")
    attempt = connection.execute(
        """SELECT node_id,attempt FROM node_runs WHERE run_id=%s AND status='unknown'
           ORDER BY started_at DESC,attempt DESC LIMIT 1""", (run_id,),
    ).fetchone()
    if not attempt:
        raise Problem(409, "NOT_RECONCILABLE", "No hay un efecto pendiente de reconciliar en esta ejecución.")
    node_id, number = attempt["node_id"], attempt["attempt"]
    effect = connection.execute(
        "SELECT * FROM effects WHERE root_id=%s AND node_id=%s FOR UPDATE", (run["root_id"], node_id),
    ).fetchone()
    status = effect["status"] if effect else "not_delivered"
    if status == "sending" or (status == "succeeded" and outcome != "delivered") or (
        status == "not_delivered" and outcome == "delivered"
    ):
        raise Problem(409, "RECONCILIATION_CONFLICT",
                      "El envío ya tiene otra resolución registrada o está en curso. Recargá la ejecución.")
    if outcome == "delivered":
        receipt = effect["result"] if status == "succeeded" else {
            "status": "reconciled", "idempotency_key": digest([str(run["root_id"]), node_id]), "delivered": True,
        }
        if status == "unknown":
            connection.execute(
                """UPDATE effects SET status='succeeded',result=%s,reconciled_by=%s,reconciled_at=now()
                   WHERE root_id=%s AND node_id=%s""", (jsonb(receipt), owner, run["root_id"], node_id),
            )
        connection.execute(
            """UPDATE node_runs SET status='succeeded',output=%s,error_code=NULL,finished_at=now()
               WHERE run_id=%s AND node_id=%s AND attempt=%s""", (jsonb(receipt), run_id, node_id, number),
        )
        append_event(connection, run_id, "effect.reconciled", node_id, number, outcome=outcome)
        # Resume the remaining nodes. Time spent waiting for the operator does not count against the run budget.
        connection.execute(
            """UPDATE runs SET status='queued',error_code=NULL,available_at=now(),lane=NULL,
               pause_seconds=pause_seconds+EXTRACT(EPOCH FROM (now()-COALESCE(finished_at,now()))),
               finished_at=NULL,lease_token=NULL,lease_until=NULL WHERE id=%s""", (run_id,),
        )
        return {"status": "queued"}
    # Not delivered: forget the intent so a replay may send again with the same idempotency key.
    connection.execute("DELETE FROM effects WHERE root_id=%s AND node_id=%s", (run["root_id"], node_id))
    connection.execute(
        """UPDATE node_runs SET status='failed',error_code='EFFECT_NOT_DELIVERED',finished_at=now()
           WHERE run_id=%s AND node_id=%s AND attempt=%s""", (run_id, node_id, number),
    )
    append_event(connection, run_id, "effect.reconciled", node_id, number, outcome=outcome)
    finish_run(connection, run_id, "failed", "EFFECT_NOT_DELIVERED")
    return {"status": "failed"}


def purge_retention(connection, days, batch=500):
    """Delete finished runs older than the retention window, with their events, approvals, artifacts and effects.

    Runs awaiting reconciliation and active runs are never purged. A run is removed only after its replays, so
    origin references and shared effect receipts stay consistent. Expired sessions are removed too.
    """
    connection.execute("DELETE FROM sessions WHERE expires_at<=now()")
    if days <= 0:
        return 0
    total = 0
    while True:
        removed = connection.execute(
            """DELETE FROM runs WHERE id IN (
                 SELECT r.id FROM runs r
                 WHERE r.status IN ('succeeded','failed','cancelled')
                   AND r.finished_at < now() - make_interval(days=>%s)
                   AND NOT EXISTS (SELECT 1 FROM runs c WHERE c.origin_id=r.id)
                 ORDER BY r.finished_at LIMIT %s FOR UPDATE SKIP LOCKED)""", (days, batch),
        ).rowcount
        total += removed
        if not removed:
            return total
