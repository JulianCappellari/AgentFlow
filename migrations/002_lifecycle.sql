-- WorkflowVersion lifecycle: published -> archived. Archived versions keep their history but accept no new runs.
ALTER TABLE versions ADD COLUMN archived_at timestamptz;

-- Transient generation progress for the active LLM node. Cleared when the node settles.
ALTER TABLE runs ADD COLUMN progress jsonb;

-- Manual reconciliation of effects whose delivery could not be confirmed.
ALTER TABLE effects ADD COLUMN reconciled_by uuid;
ALTER TABLE effects ADD COLUMN reconciled_at timestamptz;

CREATE INDEX versions_workflow_idx ON versions (workflow_id);
