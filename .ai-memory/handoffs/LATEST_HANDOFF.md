# Latest handoff

- From: Claude Code
- To: any
- Date: 2026-11-29, America/Buenos_Aires
- Task: AF-20261129-002 (P-20261129-003); previous AF-20261129-001
- Status: DONE
- Git: main tracks https://github.com/JulianCappellari/AgentFlow.git. GitHub Actions passed on the first push (run 46322664923).
- Runtime: Compose at http://127.0.0.1:3000 healthy with migrations 001-003, worker lanes llm=1 cpu=3, retention 90 days, `backup` service writing to .agentflow/backups/daily, logs capped 3x10 MB. Data preserved (2 workflows, 2 runs). QA DB agentflow-ui-check-db-1 stopped.
- New env vars: MAX_CONCURRENT_LLM, MAX_CPU_TASKS, RETENTION_DAYS, BACKUP_INTERVAL_HOURS, BACKUP_KEEP_DAYS, BACKUP_DIR (see .env.example).
- Verification: 55 backend, 16 Edge E2E (real Ollama + httpbin.org), lint, typecheck, Ruff; restore drill; 3x evaluation; 10-min load test.
- Pending: human review of the manual sample; RAM target with other apps closed; Ollama tail latency under memory pressure; screen reader and touchscreen.
- Session record: ../sessions/2026-11/AF-20261129-002.md
