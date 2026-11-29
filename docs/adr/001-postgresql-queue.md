# 001. Use PostgreSQL as the queue and source of truth

Status: accepted.

Next.js, React Flow, FastAPI and PostgreSQL follow the supplied architecture. Vite and SQLite would reduce initial setup, but change the specified runtime and locking strategy. A broker would add a service and coordination between persistence and enqueue. PostgreSQL supports both with one transaction and can be restored from a single database backup.

Versions own a JSONB graph snapshot. The API validates node IDs, edges and schemas before insertion. Node attempts, approvals, output artifacts and events are relational. A standalone worker uses a PostgreSQL advisory lock as a host-wide scheduling guard, checks leases and uses fenced writes. This serializes CPU nodes as well as inference and avoids GPU contention in the initial single-station deployment.
