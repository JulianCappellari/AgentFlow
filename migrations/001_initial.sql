CREATE TABLE workflows (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    name text NOT NULL,
    description text NOT NULL DEFAULT '',
    draft jsonb NOT NULL,
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX workflows_owner_updated_idx ON workflows (owner_id, updated_at DESC);

CREATE TABLE versions (
    id uuid PRIMARY KEY,
    workflow_id uuid NOT NULL REFERENCES workflows(id),
    number integer NOT NULL CHECK (number > 0),
    revision integer NOT NULL,
    graph jsonb NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workflow_id, number),
    UNIQUE (workflow_id, revision)
);

CREATE TABLE runs (
    id uuid PRIMARY KEY,
    version_id uuid NOT NULL REFERENCES versions(id),
    owner_id uuid NOT NULL,
    origin_id uuid REFERENCES runs(id),
    root_id uuid NOT NULL,
    idempotency_key text NOT NULL,
    input jsonb NOT NULL,
    input_hash text NOT NULL,
    status text NOT NULL CHECK (status IN ('queued','running','waiting_approval','succeeded','failed','cancelled','unknown')),
    result jsonb,
    error_code text,
    event_seq integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    paused_at timestamptz,
    pause_seconds double precision NOT NULL DEFAULT 0,
    finished_at timestamptz,
    lease_token uuid,
    lease_until timestamptz,
    cancel_requested boolean NOT NULL DEFAULT false,
    UNIQUE (owner_id, idempotency_key)
);
CREATE INDEX runs_version_idx ON runs (version_id);
CREATE INDEX runs_owner_created_idx ON runs (owner_id, created_at DESC);
CREATE INDEX runs_origin_idx ON runs (origin_id);
CREATE INDEX runs_queue_idx ON runs (available_at) WHERE status IN ('queued','running');

CREATE TABLE node_runs (
    run_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    node_id text NOT NULL,
    attempt integer NOT NULL CHECK (attempt BETWEEN 1 AND 3),
    status text NOT NULL CHECK (status IN ('running','waiting_approval','succeeded','failed','skipped','cancelled','unknown')),
    output jsonb,
    branch boolean,
    error_code text,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (run_id,node_id,attempt)
);

CREATE TABLE run_events (
    run_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    seq integer NOT NULL,
    type text NOT NULL,
    node_id text,
    attempt integer,
    data jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id,seq)
);

CREATE TABLE approvals (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    node_id text NOT NULL,
    attempt integer NOT NULL,
    actor_id uuid,
    status text NOT NULL CHECK (status IN ('pending','approved','rejected','expired','cancelled')),
    review jsonb NOT NULL,
    payload_hash text NOT NULL,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz,
    UNIQUE (run_id,node_id,attempt),
    FOREIGN KEY (run_id,node_id,attempt) REFERENCES node_runs(run_id,node_id,attempt) ON DELETE CASCADE
);
CREATE INDEX approvals_pending_idx ON approvals (expires_at) WHERE status = 'pending';

CREATE TABLE artifacts (
    run_id uuid NOT NULL,
    node_id text NOT NULL,
    attempt integer NOT NULL,
    payload jsonb NOT NULL,
    sha256 text NOT NULL,
    PRIMARY KEY (run_id,node_id,attempt),
    FOREIGN KEY (run_id,node_id,attempt) REFERENCES node_runs(run_id,node_id,attempt) ON DELETE CASCADE
);

CREATE TABLE credential_refs (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    name text NOT NULL,
    connector text NOT NULL,
    destination text NOT NULL,
    encrypted_value bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX credential_refs_owner_idx ON credential_refs (owner_id);

CREATE TABLE effects (
    root_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    node_id text NOT NULL,
    payload_hash text NOT NULL,
    status text NOT NULL CHECK (status IN ('sending','succeeded','unknown')),
    result jsonb,
    PRIMARY KEY (root_id,node_id)
);

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,
    owner_id uuid NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX sessions_expiry_idx ON sessions (expires_at);
