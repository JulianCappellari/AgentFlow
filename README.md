# AgentFlow

AgentFlow is a local workflow studio for combining deterministic rules, Ollama inference and human decisions. Build a visual directed acyclic graph, validate and publish it, then follow each execution from its original input to its stored result.

![AgentFlow workflow editor](docs/visual-review/editor-1440.png)

[Watch the 2-minute walkthrough](docs/visual-review/agentflow-demo.mp4)

## Local setup

On Windows, start Docker Desktop with its Linux engine and open Ollama. Python 3.12 or later is needed for the setup and backup scripts. The full Compose setup runs Node.js, the API, the worker and PostgreSQL in containers.

```powershell
python scripts/setup.py
docker compose --env-file .env -f infra/compose.yaml up -d --build --wait
```

Open [AgentFlow on this machine](http://127.0.0.1:3000) and use the value of `AGENTFLOW_ACCESS_KEY` in the generated `.env` to sign in. Setup preserves an existing configuration. Keep the key private and backed up separately. It also protects encrypted connector credentials.

If port 3000 is taken, set `AGENTFLOW_WEB_PORT` and `PUBLIC_ORIGIN` (for example `3001` and `http://127.0.0.1:3001`) before `docker compose up`. New to the app? Follow the step-by-step [practice guide in Spanish](docs/GUIA_DE_PRACTICA.md).

To try the app without downloading a model, choose **Soporte sin modelo**, publish the graph and run it with the proposed input. Review the resulting request and open **Resultado** in the execution. For real inference, use **Soporte con IA**. The default is [Qwen3.5 9B](https://ollama.com/library/qwen3.5%3A9b), Apache 2.0. Run `ollama list` first. If the model is absent, run `ollama pull qwen3.5:9b` with adequate disk space, or set `MODEL_TAG` to a local installed model and create a new template.

The standard Compose configuration publishes only the browser port and binds it to loopback. The container connects to Ollama via `host.docker.internal:11434`. If Docker Desktop cannot reach the Windows listener, use the native launcher below. You can also run AgentFlow with the deterministic template while Ollama is stopped.

### Native development and Ollama fallback

Stop the Compose web stack before taking over port 3000. `docker compose --env-file .env -f infra/compose.yaml stop web api worker` keeps the volume. The development override publishes PostgreSQL on loopback port 5543.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --require-hashes -r apps/api/requirements.txt
npm.cmd --prefix apps/web ci --ignore-scripts
.venv\Scripts\python.exe scripts/start-local.py
```

The launcher applies migrations and starts Next.js, FastAPI and the worker. Press Ctrl+C to stop them. PostgreSQL remains running. A production build is available with `npm.cmd --prefix apps/web run build` and the native launcher’s `--production` option.

## Architecture and features

- Next.js and React Flow provide the canvas, node inspector, run history and approval inbox. Workflow drafts use optimistic revisions.
- FastAPI validates and publishes immutable PostgreSQL snapshots. Pydantic defines inputs. Published versions preserve the prompt, model tag, schema and generation limits.
- The separate Python worker claims persistent work with leases, executes the active branches in topological order, and stores attempts, events, approvals and JSON artifacts. Replay creates a separate run linked to its origin.
- The supported nodes are manual trigger, transformation, condition, local LLM, approval, HTTP and output. Transform templates support whole-value references such as `"$input.ticket"` and `"$value.summary"`.
- The run timeline uses event sequence numbers to reconcile missed updates. The frontend also checks persisted state while the run is active. While a local LLM node generates, the same SSE stream carries a transient preview of the partial output and token count.
- Published versions can be archived: they keep their history but accept no new runs or replays. A workflow can be deleted with its versions, runs, events, approvals and results once no run is active or awaiting reconciliation. Connector credentials can be deleted from **Integraciones**.

See [architecture and operational details](docs/ARCHITECTURE.md), the [product requirements](docs/PRODUCT.md) and the [OpenAPI contract](packages/contracts/openapi.json).

## Security and operations

AgentFlow is configured for a single trusted local operator. Requests use an expiring HttpOnly session and object-level authorization. The worker accepts declarative operations and gives the language model no tools. Stored content remains in PostgreSQL. Request logs include identifiers, status and latency.

To enable an HTTP integration, set `AGENTFLOW_CONNECTORS` in `.env` to a JSON map from aliases to exact HTTPS endpoints, for example `{"support":"https://receiver.example.test/intake"}` with your own endpoint substituted. Restart the API and worker. Use the alias in an HTTP node directly after an approval node. A destination-bound Bearer token can be added in **Integraciones**. The worker pins the validated public IP for the connection, verifies TLS for the configured hostname, disables redirects and sends a stable idempotency key across replays. Review the displayed payload and destination before approving. If a run lands in **Por reconciliar**, the run page shows the idempotency key. Check the receiver’s records, then choose **Lo recibió** (the run continues and replays reuse the receipt) or **No lo recibió** (the run fails and a replay asks for a new approval and resends with the same key).

To back up the bundled PostgreSQL database and run a restore rehearsal:

The Compose `backup` service writes one archive at start and then every `BACKUP_INTERVAL_HOURS` (default 24) to `.agentflow/backups/daily`, with a manifest holding its SHA-256 and row counts, and keeps `BACKUP_KEEP_DAYS` (default 14). Set `BACKUP_DIR` to place them on another protected disk. Manual archives and restore checks:

```powershell
python scripts/backup.py create .agentflow/backups/agentflow.dump
python scripts/backup.py verify .agentflow/backups/agentflow.dump
python scripts/backup.py drill .agentflow/backups/daily
```

`drill` restores the newest archive into a separate temporary PostgreSQL container, compares the restored counts with the manifest and reports the restore time against the two-hour recovery objective. Choose a new file per manual backup. A dump can contain workflow data, inputs and artifacts. Store it on a protected volume. Keep the access key separately if you need to recover connector credentials. The verification command uses a fresh temporary database and compares the archive checksum before restoring.

## Verification and evaluation

The following commands use the native PostgreSQL override and build isolated test databases:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.in
.venv\Scripts\python.exe scripts/start-local.py --check-only
.venv\Scripts\python.exe scripts/test-backend.py -q
npm.cmd --prefix apps/web run lint
npm.cmd --prefix apps/web run typecheck
$env:AGENTFLOW_E2E_OLLAMA = '1'
# Optional: real delivery to httpbin.org with synthetic payloads
$env:AGENTFLOW_E2E_EXTERNAL = '1'
.venv\Scripts\python.exe scripts/test-browser.py
$env:PYTHONPATH = 'apps/api'
.venv\Scripts\python.exe scripts/evaluate.py
```

The browser suite uses installed Microsoft Edge on Windows. On Linux, install Playwright Chromium with `npx playwright install chromium` from `apps/web`. The real-model browser test is opt-in. The deterministic tests use synthetic content and a receiver double.

`scripts/evaluate.py` runs every ticket three times, compares the model with a fixed keyword baseline and writes a sample for manual review to `evals/manual-review-support-v2.md`. `scripts/load-test.py --duration 600` measures sustained load against the running install, using temporary workflows that it deletes at the end.

See the [application acceptance scenarios](docs/ACCEPTANCE.md), [verification results](docs/VERIFICATION.md), the [three-repeat evaluation](evals/support-v2-x3.json) and the [manual review sample](evals/manual-review-support-v2.md).

## Limits

This release targets one workstation and one worker process with one model lane and three CPU lanes by default. It uses a 30-node limit, a 64 KiB JSON input or output limit per value, a ten-minute active execution window and configurable run counts. Workflows support authorized public HTTPS POST destinations. User administration, team accounts, embeddings, agent tool calls and a public deployment are outside the implemented release. The provider reports embeddings and tools as unavailable capabilities. To keep the workspace responsive on narrow screens, use zoom or the node picker for large graphs.

AgentFlow uses local hardware and open-source software, with no required paid inference or hosting service. Docker Desktop has its own license terms. Hardware, storage, electricity and any external connector costs are separate.
