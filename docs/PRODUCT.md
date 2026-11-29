# AgentFlow product

AgentFlow is a local workspace for operators who need to turn a repeatable task into a visual, auditable graph. The first release serves one local operator, who can design, run and approve workflows. A synthetic support fixture classifies urgency, branches deterministically, prompts for review when critical and stores the result. A second fixture exercises the same workflow without a model.

| Requirement | Observable result |
| --- | --- |
| RF-01 / RF-02 | Create a workflow, edit node configuration and connections, retain drafts across refreshes, and receive explicit graph errors for cycles, unreachable nodes, invalid branches and incompatible types. |
| RF-03 / RF-04 | Publish an immutable snapshot with explicit model, prompt, output schema and budget. Concurrent draft edits require a refresh. |
| RF-05 / RF-06 | Save the input and version before execution. Execute only matching branches. Joins wait for all activated inputs and skipped branches stay visible. |
| RF-07 / RF-09 | Retry transient, replay-safe failures up to twice. Cancel queued, active or paused runs and block future nodes. |
| RF-08 | Pause for a human decision. Bind the decision to the payload and destination, expire it and reject duplicate decisions. |
| RF-10 / RF-12 | Send approved JSON only to exact configured HTTPS destinations. Persist effect identity across replays and mark ambiguous effects for reconciliation. |
| RF-11 | Show chronological, replayable events, node attempts, errors and the final artifact. |

The installation is local-first. The browser binds to loopback, object access is checked on the API, and the model has no tools. The first budget is 30 nodes, 64 KiB run input, one worker and a ten-minute active execution window. See the specification for benchmark targets. Repositories, arbitrary code, public sharing and multi-tenant access are outside this release.

Experience mode is **Product**. The visual graph and run history are the primary surfaces. The chosen language for the interface is Spanish, with an English setup guide.
