import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections import deque
from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .config import OPERATOR, Settings
from .contracts import (CredentialInput, CreateWorkflow, Decision, Login, Publish, Reconciliation, ReplayInput, RunInput,
                        SaveDraft)
from .database import TERMINAL, Database, jsonb
from .fixtures import fixture
from .graph import MAX_GRAPH_BYTES, digest
from .integrations import NodeError, OllamaProvider, cipher, connector_url
from .service import (Problem, archive_version, cancel, check_json, check_revision, decide, delete_workflow, enqueue,
                      not_found, owned_run, owned_workflow, publish, reconcile, validated_graph)


logger = logging.getLogger(__name__)
COOKIE = "agentflow_session"
MAX_BODY = 256 * 1024


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def build_app(settings: Settings) -> FastAPI:
    db = Database(settings.database_url)
    app = FastAPI(title="AgentFlow", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    recent_login_failures = deque()
    login_lock = Lock()

    def error(request, status, code, message, details=None):
        return JSONResponse({"code": code, "message": message, "request_id": request.state.request_id, "details": details}, status)

    @app.middleware("http")
    async def guard(request, call_next):
        request.state.request_id = uuid4().hex
        started = time.perf_counter()
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            header = request.headers.get("origin")
            if (header and header != settings.public_origin) or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
                return error(request, 403, "ORIGIN_DENIED", "Origen no autorizado.")
            if not header and request.cookies.get(COOKIE):
                return error(request, 403, "ORIGIN_REQUIRED", "Se requiere el origen de la sesión.")
            if request.method in {"POST", "PUT", "PATCH"}:
                if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
                    return error(request, 415, "CONTENT_TYPE", "Enviá application/json.")
                chunks = bytearray()
                async for chunk in request.stream():
                    chunks.extend(chunk)
                    if len(chunks) > MAX_BODY:
                        return error(request, 413, "BODY_LIMIT", "El cuerpo supera el límite.")
                request._body = bytes(chunks)
        response = await call_next(request)
        response.headers["x-request-id"] = request.state.request_id
        response.headers.setdefault("cache-control", "no-store")
        response.headers["x-content-type-options"] = "nosniff"
        route = request.scope.get("route")
        if route and request.url.path != "/health":
            logger.info("request id=%s method=%s route=%s status=%s duration_ms=%s", request.state.request_id,
                        request.method, route.path, response.status_code, round((time.perf_counter() - started) * 1000))
        return response

    @app.exception_handler(Problem)
    async def domain_error(request, exc):
        return error(request, exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return error(request, 422, "INVALID_REQUEST", "Revisá los datos ingresados.",
                     [{"field": ".".join(map(str, item["loc"])), "type": item["type"]} for item in exc.errors()])

    @app.exception_handler(psycopg.Error)
    async def database_error(request, exc):
        logger.warning("database_unavailable id=%s type=%s", request.state.request_id, type(exc).__name__)
        return error(request, 503, "DATABASE_UNAVAILABLE", "La base local no está disponible.")

    def session(request: Request):
        token = request.cookies.get(COOKIE, "")
        if len(token) != 43:
            raise Problem(401, "AUTH_REQUIRED", "Iniciá sesión para continuar.")
        with db.connect() as connection:
            row = connection.execute(
                "SELECT owner_id FROM sessions WHERE token_hash=%s AND expires_at>now()", (token_hash(token),),
            ).fetchone()
        if not row:
            raise Problem(401, "AUTH_REQUIRED", "La sesión venció. Volvé a ingresar.")
        return row["owner_id"]

    Owner = Annotated[UUID, Depends(session)]

    @app.get("/health")
    def health():
        with db.connect() as connection:
            connection.execute("SELECT 1 FROM schema_migrations LIMIT 1")
        return {"ready": True}

    @app.post("/v1/session")
    def login(body: Login):
        with login_lock:
            now = time.monotonic()
            while recent_login_failures and now - recent_login_failures[0] > 60:
                recent_login_failures.popleft()
            if len(recent_login_failures) >= 10:
                raise Problem(429, "LOGIN_LIMIT", "Esperá un minuto para volver a intentar.")
            if not hmac.compare_digest(body.key.encode(), settings.access_key.encode()):
                recent_login_failures.append(now)
                raise Problem(401, "INVALID_KEY", "La clave de acceso es incorrecta.")
            recent_login_failures.clear()
        token = secrets.token_urlsafe(32)
        with db.connect() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at<=now()")
            connection.execute("INSERT INTO sessions VALUES (%s,%s,now()+interval '12 hours')", (token_hash(token), OPERATOR))
        response = JSONResponse({"operator": "Operador local"})
        response.set_cookie(COOKIE, token, max_age=43200, httponly=True, samesite="strict",
                            secure=settings.public_origin.startswith("https://"), path="/")
        return response

    @app.get("/v1/session")
    def get_session(owner: Owner):
        return {"operator": "Operador local", "model": settings.model}

    @app.delete("/v1/session")
    def logout(request: Request, owner: Owner):
        with db.connect() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash=%s AND owner_id=%s",
                               (token_hash(request.cookies[COOKIE]), owner))
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=settings.public_origin.startswith("https://"))
        return response

    @app.get("/v1/models")
    async def models(owner: Owner):
        return await OllamaProvider(settings).health()

    @app.get("/v1/node-types")
    def node_types(owner: Owner):
        return {"types": ["trigger", "llm", "transform", "condition", "approval", "http", "output"]}

    @app.get("/v1/connectors")
    def connectors(owner: Owner):
        output = []
        for alias in settings.connectors:
            try:
                output.append({"name": alias, "destination": connector_url(settings, alias), "method": "POST"})
            except NodeError:
                continue
        return output

    @app.get("/v1/credentials")
    def credentials(owner: Owner):
        with db.connect() as connection:
            return connection.execute("SELECT id,name,connector,created_at FROM credential_refs WHERE owner_id=%s ORDER BY created_at DESC",
                                      (owner,)).fetchall()

    @app.post("/v1/credentials", status_code=201)
    def create_credential(body: CredentialInput, owner: Owner):
        check_json(body.name)
        try:
            destination = connector_url(settings, body.connector)
        except NodeError as exc:
            raise Problem(422, exc.code, "Elegí un conector configurado.") from exc
        ciphertext = cipher(settings.access_key).encrypt(body.token.encode())
        with db.connect() as connection:
            return connection.execute(
                """INSERT INTO credential_refs(id,owner_id,name,connector,destination,encrypted_value)
                   VALUES (%s,%s,%s,%s,%s,%s) RETURNING id,name,connector,created_at""",
                (uuid4(), owner, body.name, body.connector, destination, ciphertext),
            ).fetchone()

    @app.delete("/v1/credentials/{credential_id}")
    def delete_credential(credential_id: UUID, owner: Owner):
        with db.connect() as connection:
            if not connection.execute("DELETE FROM credential_refs WHERE id=%s AND owner_id=%s RETURNING id",
                                      (credential_id, owner)).fetchone():
                raise not_found()
        return {"deleted": True}

    @app.get("/v1/workflows")
    def workflows(owner: Owner, offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 50):
        with db.connect() as connection:
            return connection.execute(
                """SELECT w.id,w.name,w.description,w.updated_at,w.revision,v.number AS version,
                          jsonb_array_length(w.draft->'nodes') AS node_count
                   FROM workflows w LEFT JOIN LATERAL (
                     SELECT number FROM versions WHERE workflow_id=w.id AND archived_at IS NULL ORDER BY number DESC LIMIT 1
                   ) v ON true WHERE w.owner_id=%s ORDER BY w.updated_at DESC,w.id LIMIT %s OFFSET %s""",
                (owner, limit, offset),
            ).fetchall()

    @app.post("/v1/workflows", status_code=201)
    def create_workflow(body: CreateWorkflow, owner: Owner):
        check_json([body.name, body.description])
        with db.connect() as connection:
            return connection.execute(
                "INSERT INTO workflows(id,owner_id,name,description,draft) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                (uuid4(), owner, body.name, body.description, jsonb(fixture(body.template, settings.model))),
            ).fetchone()

    @app.get("/v1/workflows/{workflow_id}")
    def workflow(workflow_id: UUID, owner: Owner):
        with db.connect() as connection:
            workflow_row = owned_workflow(connection, owner, workflow_id)
            versions = connection.execute(
                "SELECT id,number,revision,published_at,archived_at FROM versions WHERE workflow_id=%s ORDER BY number DESC",
                (workflow_id,),
            ).fetchall()
        return {key: value for key, value in workflow_row.items() if key != "owner_id"} | {"versions": versions}

    @app.delete("/v1/workflows/{workflow_id}")
    def remove_workflow(workflow_id: UUID, owner: Owner):
        with db.connect() as connection:
            return delete_workflow(connection, owner, workflow_id)

    @app.post("/v1/versions/{version_id}/archive")
    def archive(version_id: UUID, owner: Owner):
        with db.connect() as connection:
            return archive_version(connection, owner, version_id)

    @app.get("/v1/versions/{version_id}")
    def version(version_id: UUID, owner: Owner):
        with db.connect() as connection:
            row = connection.execute(
                "SELECT v.* FROM versions v JOIN workflows w ON w.id=v.workflow_id WHERE v.id=%s AND w.owner_id=%s",
                (version_id, owner),
            ).fetchone()
        if not row:
            raise not_found()
        return row

    @app.put("/v1/workflows/{workflow_id}/draft")
    def save(workflow_id: UUID, body: SaveDraft, owner: Owner):
        graph = body.graph.model_dump(mode="json")
        check_json([body.name, body.description, graph], MAX_GRAPH_BYTES)
        with db.connect() as connection:
            check_revision(owned_workflow(connection, owner, workflow_id, lock=True), body.revision)
            return connection.execute(
                """UPDATE workflows SET name=%s,description=%s,draft=%s,revision=revision+1,updated_at=now()
                   WHERE id=%s RETURNING revision,updated_at""",
                (body.name, body.description, jsonb(graph), workflow_id),
            ).fetchone()

    @app.post("/v1/workflows/{workflow_id}/validate")
    def validate(workflow_id: UUID, body: Publish, owner: Owner):
        with db.connect() as connection:
            current = owned_workflow(connection, owner, workflow_id)
            check_revision(current, body.revision)
            errors = validated_graph(connection, settings, owner, current["draft"])
        return {"valid": not errors, "errors": errors}

    @app.post("/v1/workflows/{workflow_id}/publish", status_code=201)
    def publish_version(workflow_id: UUID, body: Publish, owner: Owner):
        with db.connect() as connection:
            return publish(connection, settings, owner, workflow_id, body.revision)

    @app.post("/v1/versions/{version_id}/runs", status_code=202)
    def start(version_id: UUID, body: RunInput, owner: Owner):
        with db.connect() as connection:
            return enqueue(connection, settings, owner, version_id, body.input, body.idempotency_key)

    @app.get("/v1/runs")
    def runs(owner: Owner, workflow_id: UUID | None = None, offset: Annotated[int, Query(ge=0)] = 0,
             limit: Annotated[int, Query(ge=1, le=100)] = 50):
        with db.connect() as connection:
            if workflow_id:
                owned_workflow(connection, owner, workflow_id)
            return connection.execute(
                """SELECT r.id,r.status,r.created_at,r.finished_at,r.error_code,r.origin_id,w.name,
                          w.id AS workflow_id,v.number AS version
                   FROM runs r JOIN versions v ON v.id=r.version_id JOIN workflows w ON w.id=v.workflow_id
                   WHERE r.owner_id=%s AND (%s::uuid IS NULL OR w.id=%s)
                   ORDER BY r.created_at DESC,r.id LIMIT %s OFFSET %s""", (owner, workflow_id, workflow_id, limit, offset),
            ).fetchall()

    @app.get("/v1/runs/{run_id}")
    def run(run_id: UUID, owner: Owner):
        with db.connect() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            row = owned_run(connection, owner, run_id)
            details = connection.execute(
                """SELECT v.number AS version,w.name,w.id AS workflow_id FROM versions v
                   JOIN workflows w ON w.id=v.workflow_id WHERE v.id=%s""", (row["version_id"],)
            ).fetchone()
            attempts = connection.execute("SELECT * FROM node_runs WHERE run_id=%s ORDER BY started_at,node_id,attempt", (run_id,)).fetchall()
            approvals = connection.execute(
                """SELECT id,node_id,status,payload_hash,review,expires_at FROM approvals
                   WHERE run_id=%s ORDER BY created_at""", (run_id,),
            ).fetchall()
            artifacts = connection.execute("SELECT node_id,attempt,sha256 FROM artifacts WHERE run_id=%s", (run_id,)).fetchall()
            # Effect intents are shared by the original run and its replays. Show those this run reached.
            effects = connection.execute(
                """SELECT e.node_id,e.status,e.reconciled_at FROM effects e
                   WHERE e.root_id=%s AND EXISTS (SELECT 1 FROM node_runs n WHERE n.run_id=%s AND n.node_id=e.node_id)
                   ORDER BY e.node_id""", (row["root_id"], run_id),
            ).fetchall()
        for effect in effects:
            effect["idempotency_key"] = digest([str(row["root_id"]), effect["node_id"]])
        keys = ("id", "version_id", "origin_id", "status", "input", "result", "error_code", "created_at",
                "started_at", "finished_at", "cancel_requested", "event_seq", "progress")
        return {key: row[key] for key in keys} | details | {"attempts": attempts, "approvals": approvals,
                                                            "artifacts": artifacts, "effects": effects}

    def events_since(run_id, after, limit=100):
        with db.connect() as connection:
            return connection.execute(
                "SELECT seq,type,node_id,attempt,data,created_at FROM run_events WHERE run_id=%s AND seq>%s ORDER BY seq LIMIT %s",
                (run_id, after, limit),
            ).fetchall()

    @app.get("/v1/runs/{run_id}/events")
    def events(run_id: UUID, owner: Owner, after: Annotated[int, Query(ge=0)] = 0):
        with db.connect() as connection:
            owned_run(connection, owner, run_id)
        return events_since(run_id, after)

    @app.get("/v1/runs/{run_id}/stream")
    async def stream(request: Request, run_id: UUID, owner: Owner, after: Annotated[int, Query(ge=0)] = 0):
        def authorized():
            with db.connect() as connection:
                owned_run(connection, owner, run_id)

        await run_in_threadpool(authorized)
        last = request.headers.get("last-event-id", "")
        cursor = max(after, int(last)) if last.isdecimal() and len(last) < 10 and last.isascii() else after

        def progress():
            with db.connect() as connection:
                return connection.execute("SELECT progress FROM runs WHERE id=%s", (run_id,)).fetchone()["progress"]

        async def generate():
            nonlocal cursor
            shown = None
            for tick in range(150):
                if await request.is_disconnected():
                    return
                try:
                    if tick % 5 == 0:
                        await run_in_threadpool(session, request)
                        await run_in_threadpool(authorized)
                    rows = await run_in_threadpool(events_since, run_id, cursor)
                    partial = await run_in_threadpool(progress)
                except (Problem, psycopg.Error):
                    return
                for event in rows:
                    cursor = event["seq"]
                    yield f"id: {cursor}\ndata: {json.dumps(event, default=str)}\n\n"
                if partial != shown:
                    # The token preview is transient: it has no sequence id and never moves the reconnection cursor.
                    shown = partial
                    yield f"event: progress\ndata: {json.dumps(partial)}\n\n"
                elif not rows:
                    yield ": keepalive\n\n"
                await asyncio.sleep(0.2)

        return StreamingResponse(generate(), media_type="text/event-stream",
                                 headers={"x-accel-buffering": "no", "cache-control": "no-store, no-transform"})

    @app.post("/v1/runs/{run_id}/cancel")
    def cancel_run(run_id: UUID, owner: Owner):
        with db.connect() as connection:
            return cancel(connection, owner, run_id)

    @app.post("/v1/runs/{run_id}/retry", status_code=202)
    def replay(run_id: UUID, body: ReplayInput, owner: Owner):
        with db.connect() as connection:
            return enqueue(connection, settings, owner, None, None, body.idempotency_key, parent=run_id)

    @app.delete("/v1/runs/{run_id}")
    def purge(run_id: UUID, owner: Owner):
        with db.connect() as connection:
            row = owned_run(connection, owner, run_id, lock=True)
            if row["status"] not in TERMINAL or row["status"] == "unknown":
                raise Problem(409, "RUN_PROTECTED", "La ejecución activa o por reconciliar debe conservarse.")
            if connection.execute("SELECT 1 FROM runs WHERE origin_id=%s", (run_id,)).fetchone():
                raise Problem(409, "RUN_HAS_REPLAYS", "Eliminá primero las reejecuciones relacionadas.")
            connection.execute("DELETE FROM runs WHERE id=%s", (run_id,))
        return {"deleted": True}

    @app.post("/v1/runs/{run_id}/reconcile")
    def reconcile_run(run_id: UUID, body: Reconciliation, owner: Owner):
        with db.connect() as connection:
            return reconcile(connection, owner, run_id, body.outcome)

    @app.get("/v1/approvals")
    def approvals(owner: Owner, offset: Annotated[int, Query(ge=0)] = 0):
        with db.connect() as connection:
            return connection.execute(
                """SELECT a.id,a.run_id,a.node_id,a.review,a.payload_hash,a.expires_at,w.name
                   FROM approvals a JOIN runs r ON r.id=a.run_id JOIN versions v ON v.id=r.version_id
                   JOIN workflows w ON w.id=v.workflow_id
                   WHERE r.owner_id=%s AND a.status='pending' AND a.expires_at>now()
                   ORDER BY a.expires_at,a.id LIMIT 50 OFFSET %s""", (owner, offset),
            ).fetchall()

    @app.post("/v1/approvals/{approval_id}/decide")
    def decide_approval(approval_id: UUID, body: Decision, owner: Owner):
        with db.connect() as connection:
            return decide(connection, owner, approval_id, body)

    return app


def create_app():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return build_app(Settings.load())
