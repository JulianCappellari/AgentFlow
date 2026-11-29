# Business rules

- BR-01: publish only valid DAGs with one trigger, explicit conditions and connected terminal output.
- BR-02: a run pins a published version and uses idempotency keys. Joins consume active predecessor values only.
- BR-03: an HTTP node can run only after a valid, unexpired review matching the exact payload and configured destination.
- BR-04: replay-safe transient failures have two retries. Ambiguous external outcomes stop and require manual reconciliation.
- BR-05: cancellation blocks future nodes and cooperatively interrupts inference. Durable events and attempts describe the result.
