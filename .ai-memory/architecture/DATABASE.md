# Database

Schema and indexes live in ../../migrations/001_initial.sql. The migration runner serializes schema changes. Run events append under the run row lock. A published graph is JSONB and relational node attempts, approvals and artifacts retain references to the published version through the run. The backup script verified an isolated restore of two synthetic runs.
