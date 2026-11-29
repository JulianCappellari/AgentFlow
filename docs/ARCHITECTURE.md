# Architecture

```mermaid
flowchart LR
  O[Local operator] --> W[Next.js / React Flow]
  W -->|same-origin REST / SSE| A[FastAPI]
  A --> P[(PostgreSQL)]
  E[Python worker] <-->|leases and checkpoints| P
  E --> L[Ollama on Windows]
  E -->|approved POST| H[Configured HTTPS endpoint]
```

## Runtime and data

- **API boundary.** The Next.js rewrite connects the browser to FastAPI. A loopback origin check protects mutations. Session tokens are random, hashed in PostgreSQL, expire after 12 hours and can be revoked on sign-out. Workflow, version, run, approval and credential access is scoped to the authenticated owner. The initial login maps to one fixed operator.
- **Graph storage.** Workflows keep one mutable draft and an integer edit revision. Each published version stores the fully validated graph and normalized node configs as a JSONB snapshot. Draft validation checks topology and statically known incompatible JSON paths. Runtime handlers validate dynamic paths and outputs.
- **Queue.** The run row is the persistent job. One worker process holds a database advisory lock and runs independent lanes, each with its own connection: `MAX_CONCURRENT_LLM` lanes (default 1) take only model nodes and `MAX_CPU_TASKS` lanes (default 3) take every other node, so deterministic runs keep moving while the GPU generates. A lane whose next node belongs to the other kind rolls its claim back and skips that run. Each lane claims the next available run with row locking, stores the next attempt before I/O, and retains a fencing token while executing it. It checks cancellation during inference and renews its lease while working. After lease expiry safe work can be retried within the remaining budget. Waiting for an approval releases the worker and pauses the active deadline.
- **Retention and logs.** Once an hour the worker deletes finished runs older than `RETENTION_DAYS` (default 90, 0 disables), with their events, approvals, artifacts and effect receipts. Replays are removed before their origin; runs awaiting reconciliation and active runs are never purged. Container logs are capped at three 10 MB files per service.
- **Branches and joins.** Each node waits until earlier topological dependencies resolve. Edges from a condition activate only on their typed predicate result. An OR branch contributes only its active value. A join with several active predecessors receives an object keyed by their node IDs. An unreachable branch records a skipped attempt.
- **Effects.** An HTTP node requires exactly one incoming edge, directly from an approval. The worker compares the stored review hash, payload and exact method, destination and credential. It commits the effect intent before dispatch. Recovery from a lease loss after intent yields `unknown`. Replay reuses a confirmed receipt for the same root run and node. A payload change fails closed.
- **Persistence and traceability.** Attempts, approvals, events, artifacts, effect receipts and sessions use relational tables and uniqueness constraints. Events advance with each mutation and are committed in the same transaction. Output artifacts are stored in PostgreSQL with a SHA-256 hash. LLM events include model digest, prompt SHA-256, context, timing and token counts.

## Operator and administrator

The same local user operates and approves workflows in this release. Administrative connector configuration is read from the process environment. Credentials are encrypted with a key derived from the local access key, and bound to one exact destination. To change the access key, first plan re-enrollment of connector credentials and revoke existing database sessions in a maintenance window.

Normal traffic from the browser stays on the local origin. A configured reviewed HTTPS POST is the only workflow handler that sends input to an external receiver. When testing external actions, use a receiver you own and synthetic payloads.

## Operations

The health endpoint checks the migrated database. The Integraciones view checks Ollama and lists local installed tags. If a worker terminates, restart its service and inspect the run timeline. Pending reviews expire in the worker. Export or delete completed run data as needed through the UI and backup script. Run deletion cascades to owned artifacts and events and refuses protected or referenced runs. A backup remains independently retained until its archive is removed.

If an effect is unknown, inspect the receiver and preserve the AgentFlow record until you have verified the outcome. AgentFlow does not resubmit an ambiguous effect. Reconciliation is currently an operator procedure outside the app. To find a receipt key, use the run’s root UUID and HTTP node ID with the canonical SHA-256 algorithm in `agentflow.graph.digest`, or consult the receiver’s event records for the corresponding request.

## Dependency choices

The proposed stack was retained and PostgreSQL implements the queue without an additional broker. React Flow supplies dragging, edges and keyboard navigation. Native HTML dialogs and fields cover forms. IBM Plex Sans, IBM Plex Mono and Lucide are bundled locally. CSS handles short interaction transitions. Additional motion, marketing imagery, Redis and agent orchestration libraries are unnecessary for the editor and current deterministic scheduler.
