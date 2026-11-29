# System architecture

- Next.js serves the local browser and proxies REST and SSE to FastAPI. The application does not require an external inference API.
- PostgreSQL stores workflows, revisions, queued runs, events, approvals, artifacts and encrypted credential references. One separately launched worker claims work using row locks and a lease.
- The worker calls Windows Ollama or an operator-configured HTTPS receiver. HTTP requires a matching review and receipt identity.
- [Architecture](../../docs/ARCHITECTURE.md) and [ADR](../../docs/adr/001-postgresql-queue.md).
