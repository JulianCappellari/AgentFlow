# AgentFlow project context

- Memory schema: 2.0
- Updated: 2026-11-29, America/Buenos_Aires
- Last agent: Claude Code
- Git: main tracks https://github.com/JulianCappellari/AgentFlow.git (initial push 2026-11-29, CI green).
- Evidence: verified against code, PostgreSQL tests, Compose and an Edge browser.

## Purpose

Local-first studio to create, publish and execute workflow DAGs with Ollama and human approval. One trusted local operator. The supplied specification is ../AgentFlow_Especificacion.md.

## Stack and entry points

- Next.js 16.4.6, React Flow 13.0.3, FastAPI, PostgreSQL 18 and a separate Python worker. Ollama qwen3.5:9b Q4_K_M was evaluated on an RTX 4070 SUPER.
- Start: python scripts/setup.py, then docker compose --env-file .env -f infra/compose.yaml up -d --build --wait. The UI is at http://127.0.0.1:3000.
- Checks: scripts/test-backend.py, scripts/test-browser.py, scripts/smoke-local.py, plus npm lint/typecheck/build and Ruff. See ../README.md and ../docs/VERIFICATION.md.

## Invariants and continuity

Read [PROJECT_STATE.md](PROJECT_STATE.md), [architecture/SYSTEM.md](architecture/SYSTEM.md) and [business/RULES.md](business/RULES.md). Current task [ACTIVE_TASK.md](ACTIVE_TASK.md). For transfer, use [handoffs/LATEST_HANDOFF.md](handoffs/LATEST_HANDOFF.md).
