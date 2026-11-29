-- Hint for worker lanes: which lane the run's next node needs. Cleared whenever the run is queued again.
ALTER TABLE runs ADD COLUMN lane text CHECK (lane IN ('llm','cpu'));
