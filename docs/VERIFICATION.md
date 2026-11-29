# Verification report

Environment tested on 26 November 2026. Windows 11 with Docker Desktop Engine 29.6.2, PostgreSQL 18, Node.js 24, Edge, Python 3.12 natively and Python 3.13 in Compose. The production-like installation is local at `127.0.0.1:3000`.

| Check | Result | Evidence |
| --- | --- | --- |
| Build, lint and typing | PASS | Compose built the Next.js production bundle and Python images. TypeScript, ESLint and Ruff passed. |
| Backend unit and PostgreSQL integration | PASS | 52 tests (29 November 2026). Adds reconciliation of unknown effects, shared-intent agreement, version archiving, workflow and credential deletion, encrypted Bearer credential delivery and transient LLM progress. Previously 46 tests. Covers concurrent idempotency, object access, cancellation during inference, approval expiry, invalid graphs, capped retries, cascading deletion and 20 simulated lease recoveries. |
| Browser workflow | PASS | Four regression tests and nine acceptance scenarios in Edge, including a separate unavailable-Ollama run. Tested through the UI, API, worker and database. See [acceptance scenarios](ACCEPTANCE.md). |
| API, worker and Ollama in Compose | PASS | Standard Compose app started. The deterministic and AI examples each completed with one saved artifact and 12 events. Their respective SSE streams supplied the first persisted event. |
| Security dependencies | PASS | npm production audit and pip-audit found no known advisories on the locked production dependencies after updating Cryptography to 50.0.0. These audits cover known package advisories. |
| HTTP policy and approval | PASS | Mocked receiver verified no send before approval, one effect across replay, blocked unknown outcomes, HTTPS policy and a mixed public/private DNS rejection. |
| Backup and restore | PASS | Daily Compose `backup` service (archive at start and every 24 h, 14-day retention, manifest with SHA-256 and row counts). `backup.py drill` restored the scheduled archive into a separate temporary PostgreSQL container in 3.05 s; counts matched the manifest (RTO objective 2 h). Earlier: restore rehearsed in a temporary database in 1.66 s. |
| Visual inspection | PASS | Final editor captured at 390, 768, 1024 and 1440 px. Horizontal overflow assertions passed through 320 px. Edge confirmed local IBM Plex Sans loaded, uniform 1 px node borders and a 2 px selected outline. The demo shows publishing, approval, output, validation failure and inference. |
| Accessibility checks | PASS | Selected axe WCAG A/AA rules, keyboard navigation and browser Back, active workflow indication, Escape and focus return were checked. |
| Screen reader and physical touchscreen | NOT_RUN | Automated checks used Edge and viewport emulation. |
| Live third-party HTTP | PASS | 29 November 2026, opt-in suite `apps/web/e2e/external.spec.ts` against httpbin.org with synthetic payloads: delivery with an encrypted Bearer credential, replay reusing the receipt without a second intent, a real HTTP 500 and a real 10 s read timeout both ending in **Por reconciliar**, resolved from the UI as not delivered (replay resent with the same key) and delivered (run completed). The production install still leaves the allowlist empty for the operator to configure. |
| GitHub-hosted CI | PASS | 29 November 2026, first push to JulianCappellari/AgentFlow: Ruff, pytest against PostgreSQL 18, ESLint, TypeScript and the Next.js production build passed on ubuntu-latest ([run](https://github.com/JulianCappellari/AgentFlow/actions/runs/46322664923)). Browser and Ollama suites run locally only. |

## RF traceability

## 29 November 2026 re-verification

End-to-end review against the specification found and fixed: no reconciliation path for `unknown` runs (RN-05), no `archived` version state (Annex A), no workflow or credential deletion (RNF-05), SSE without token progress (section 08), no provider capability contract (section 07), and a credential encryption bug (scrypt produced a 64-byte key, Fernet requires 32, so every credential creation failed). After the fixes: 52 backend tests, 16 Edge browser tests with real Ollama and the external receiver (1 opt-in offline test skipped), ESLint, TypeScript and Ruff passed. The Compose install was rebuilt after a verified backup; migration 002 applied and the existing workflows and runs were preserved. A manual browser check on an isolated instance confirmed reconciliation, streamed partial output (5, 16 and 27 tokens from qwen3.5:9b), archiving and deletion.

| RF | Positive evidence | Negative evidence |
| --- | --- | --- |
| 01 | Browser saves a graph and restores it after reload | Concurrent stale draft revision is rejected |
| 02 | Deterministic and AI fixtures validate | Cycles, orphans, duplicates, dangling edges, invalid branches and static scalar/path mismatches |
| 03 | Publication is idempotent for one revision and prior versions keep executing | Invalid draft publication and stale revision are rejected |
| 04 | Ollama uses prompt, schema and limits in the browser and 50-ticket evaluation | Invalid schemas and permanent model schema failures are rejected |
| 05 | Run admission stores input and version before processing | Missing or unauthorized access and conflicting idempotency cases |
| 06 | Normal and critical branches execute their selected route | The unused branch is skipped and incompatible branch labels fail validation |
| 07 | Transient failure reaches a bounded retry budget and abandoned work resumes | Permanent failure and an ambiguous HTTP intent are not retried |
| 08 | Hash-bound approval resumes the paused run | Modified hash, expired, duplicate and rejected decisions are blocked |
| 09 | Cancellation works during approval and active inference | Cancelled runs ignore late approvals and produce no downstream artifact |
| 10 | Reviewed payload reaches the test receiver once | Unknown aliases, non-HTTPS, unsafe ports, mixed DNS and missing direct approval are blocked |
| 11 | Timeline sequence matches the persisted event sequence | Unauthenticated or foreign run event access is denied |
| 12 | Replay references the parent and reuses the confirmed receipt | Unknown runs and changed requests under the same key are rejected |

## Measured performance

- **API:** 100 serial reads of `GET /v1/workflows?limit=10` through Next.js on the local Compose app. Median 17.24 ms and p95 19.71 ms.
- **Editor load:** three fresh authenticated Edge contexts on the final production build. Two 1440 px samples had LCP of 488 and 256 ms. One 390 px sample had LCP of 316 ms. Observed CLS stayed below 0.002. Transfer was 241,396 bytes of JavaScript and 9,898 bytes of CSS per sample. INP was not measured.
- **Model:** `qwen3.5:9b`, Q4_K_M, 4,096-token context, Ollama with RTX 4070 SUPER. With both prompts, all 50 synthetic tickets returned valid JSON and matched the expected class. First-token latency for cases 2–50 had a median of 262 ms and p95 of 1,998 ms with v2. The recorded v1 baseline was 220 ms median and 242 ms p95. These are separate runs on one machine. [Current v2 report](../evals/support-v2.json) · [V1 baseline](../evals/latest.json)
- **Model, three repeats (29 Nov 2026):** 150 calls, 150 valid and correct, 50/50 cases identical across repeats; warm first token median 264 ms, p95 2,686 ms. A fixed keyword baseline scored 33/50 (critical 7/20, normal 20/20, unknown 6/10). [Report](../evals/support-v2-x3.json). A ten-case sample for human review is in [manual-review-support-v2.md](../evals/manual-review-support-v2.md); it has not been reviewed by a person yet.
- **Resources:** after the real Compose run, Ollama reported 100% GPU placement for the model at 4,096 context. NVIDIA reported 9,608 of 12,282 MiB in use across the whole GPU at that moment.
- **Sustained load (29 Nov 2026):** `scripts/load-test.py --duration 600` on the Compose install with 1 model lane and 3 CPU lanes: 1 deterministic run per second plus 1 Ollama run every 4 s, critical cases auto-approved. 750 runs, 0 errors, 74.8 runs/min. Deterministic end-to-end p95 1.4 s; Ollama runs median 2.5 s, p95 28.8 s, max 45.8 s; API p95 28 ms under load. A first run exposed lock contention between lanes (Ollama p95 151 s, 76 submissions held back); migration 003 adds a lane hint and fixed it. [Report](../evals/load-test-20261129-230337.json) · [before the fix](../evals/load-test-20261129-225154.json)
- **Memory:** AgentFlow's own peak was about 9 GiB: Ollama 7.06 GiB, Docker WSL VM 1.77 GiB, AgentFlow containers 0.21 GiB. VRAM peak 11,919 of 12,282 MiB for the whole GPU (the model used 5.6 GB; the rest belongs to desktop applications). The host already used 28.7 of 31.8 GiB before the test because of other programs and peaked at 31.7 GiB, so the whole-system target (< 28 GB) could not be confirmed on this machine state. Repeat with other applications closed to verify it. The residual Ollama tail latency happened under that memory pressure; its cause was not isolated.

## Visual evidence

- [Desktop](visual-review/editor-1440.png), [small desktop](visual-review/editor-1024.png), [tablet](visual-review/editor-768.png) and [mobile](visual-review/editor-390.png).
- [Run result](visual-review/execution-1280.png) and [inference result](visual-review/execution-ollama.png).
- [Video walkthrough](visual-review/agentflow-demo.mp4). FFmpeg 9.0.2 report shows 1280 × 720 at 24 fps, 142 seconds and 818,647 bytes. The app itself uses short CSS transitions.

The requirement, stack, roles and acceptance rules were derived with `product-engineering` and its product/MVP and architecture references. The closure checks used `quality-security` and its verification, security, visual and performance gates. Full WCAG conformance and long-duration operational guarantees require separate measurements.
