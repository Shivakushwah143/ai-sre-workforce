# Preliminary requirement traceability matrix

Based on the Master Execution Instruction only. Exact approved v0.2 requirements remain unreconciled. Partial evidence must not be interpreted as a passed release gate.

| ID | Mandatory requirement | Acceptance evidence required | Current state |
|---|---|---|---|
| R01 | LangChain | Actual ChatGroq tool calls, middleware, schema validation, error paths | Not implemented |
| R02 | LangGraph | Real graph controls lifecycle, branches, parallelism, resume and interrupts | Not implemented |
| R03 | MCP | Protocol handshake, discovery, typed authorized read calls, failure tests | Not implemented |
| R04 | Deep Agents | Actual bounded planning and delegation, scoped tools, budget exhaustion test | Not implemented |
| R05 | Guardrails | Deterministic checks on inputs, evidence, outputs, actions; negative tests | Partial: policy/redaction tests only |
| R06 | AI security | Authenticated identities, RBAC/tenant isolation, injection, leakage and privilege tests across API/tool/model | Partial: local scope/role/allowlist tests, no auth or model boundary |
| R07 | Groq | Live model/tool/structured output compatibility and error smoke; pin versions | Blocked: key/dependencies unavailable |
| R08 | Incident workflow and simulated remediation | Complete graph through detect/investigate/propose/approve/remediate/verify or escalate | Partial: isolated local simulation effect |
| R09 | Governance/HITL | Authenticated independent approver, exact proposal binding, deny/reject, graph resume and audit | Partial: local policy, approval and receipt tests |
| R10 | React/Tailwind | Built application and browser tests of incident, approvals, trace and evaluation screens | Not implemented |
| R11 | Python/FastAPI | Real authenticated API, validation, OpenAPI and integration tests | Python primitives only; API not implemented |
| R12 | Docker/Compose | Build all images; start services, health checks, volumes and restart tests | Blocked runtime; configurations not implemented |
| R13 | Persistent state/recovery | Interrupt or kill/restart worker, graph continuation and effect replay without duplicates | Partial: local ledger reopen/replay tested |
| R14 | Checkpointing/retries/idempotency | Real persistent graph checkpoints; bounded retry and duplicate effect tests | Partial: local retry/idempotency; graph checkpointer absent |
| R15 | End-to-end observability | Correlated API, graph, subagent, model, MCP and policy spans across processes, metrics and logs | Partial: local trace primitive only |
| R16 | Detailed execution traces/latency | Real nested spans, retry/backoff, token usage, critical path, dashboard; measured traces | Partial: local span/overlap tests, no UI or provider spans |
| R17 | Baseline/improved benchmarks | Matched realistic datasets, actual model/tool traces, raw samples and quality comparison | Partial: synthetic reads only; no live AI comparison |
| R18 | Evaluation and simulations | Labeled cases, reproducible scoring, failures/adversarial runs with results | Partial: four fixture cases; no evaluation runner |
| R19 | Reproducibility and final archive | Resolved lockfiles, migration tests, all approved docs, complete tests and verified archive | Not satisfied |

Release requires all mandatory requirements verified, not a count of partially implemented rows.
