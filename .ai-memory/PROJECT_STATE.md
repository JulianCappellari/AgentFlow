# Project state

| Component | State | Evidence |
| --- | --- | --- |
| Local app | DONE | Compose startup with two successful synthetic workflows |
| Workflow editor | DONE | Browser-tested create, validate, publish, edit and reload |
| Persistent scheduler | DONE | PostgreSQL integration, lease checks, bounded retries and cancellation |
| Local inference | DONE | Real browser and Compose execution. 50/50 valid and correct output on synthetic dataset |
| Approval and replay | DONE | Hash binding, expiry, effects guarded by approval, replay and reconciliation tests |
| Version lifecycle and deletion | DONE | Archive, workflow and credential deletion with integration and E2E tests |
| HTTPS integration | DONE | Receiver-double tests plus live opt-in suite against httpbin.org: delivery with Bearer credential, replay reuse, real 500 and timeout reconciled from the UI. Production allowlist left empty for the operator |
| Backup | DONE | Scheduled daily archives with manifest; drill restore into a separate instance in 3 s |
| Operations | DONE | Worker lanes 1 LLM + 3 CPU, 90-day retention, bounded logs, 10-min load test 750 runs 0 errors |
| Documentation | DONE | README, architecture, evidence and responsive visuals |

Current navigation refinement and handoff are tracked in [ACTIVE_TASK.md](ACTIVE_TASK.md). Team accounts, embeddings (provider reports the capability as unavailable), agent tools and public deployment are outside this release.
