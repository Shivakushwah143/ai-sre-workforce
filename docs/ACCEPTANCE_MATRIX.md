# Requirement traceability — candidate, not release certification
| ID | Scope | Implementation | Verified evidence / remaining gate |
|---|---|---|---|
| R01 | LangChain | ChatGroq, StructuredTool, middleware, JSON report | Source only; real tool call and middleware runtime pending |
| R02 | LangGraph | StateGraph lifecycle, conditional routing, interrupt/resume, SQLite | Source only; actual graph integration skipped |
| R03 | MCP | SDK stdio initialize/list/call, scoped server | Source only; actual protocol test skipped |
| R04 | Deep Agents | Bounded leader and specialists, virtual state | Source only; actual delegation/plan and budget behavior pending |
| R05 | Guardrails | Query, evidence, report, action checks | Local negative tests pass; live guardrail adversarial coverage pending |
| R06 | AI security | Token auth, role/scope, redaction, quarantine, no mutation tools | Local API/policy tests pass; end-to-end data leakage and privilege tests pending |
| R07 | Groq | Live-only adapter, retries, configurable model | No configured key and missing packages; no live calls |
| R08 | Workflows | Detection → collection → report → approval → effect → verification | Local effect tests pass; full live lifecycle pending |
| R09 | Governance/HITL | Digest, independent approver, approval gate, audit | API/policy pass; real interrupt integration pending |
| R10 | React/Tailwind | Incident, report, approval, timeline, evaluation, benchmark UI | 2 JS utility tests pass; build and browser pending |
| R11 | FastAPI/Python | Authenticated API, job worker, validation | Local API TestClient tests pass; actual container runtime pending |
| R12 | Docker/Compose | Dockerfiles, nginx, compose, health, named volume | Docker absent; no build/start verification |
| R13 | Persistence/recovery | Durable jobs, effect receipts, graph sqlite | Local recovery/receipt pass; graph restart/kill test pending |
| R14 | Checkpoint/retry/idempotency | Graph saver, bounded retries, atomic effect | Local retry/receipt tests pass; framework recovery pending |
| R15 | E2E observability | API timing, nested spans, persisted segments, optional OTLP | Local trace/API tests pass; actual model/MCP and collector trace pending |
| R16 | Timing breakdown | Timeline, leaf bottleneck, metrics, retry and token instrumentation | Local utility pass; live timing and browser pending; no full critical-path solver |
| R17 | Benchmarking | Sequential vs parallel modes, live paired runner, median/p95 | Checkpoint synthetic benchmark measured; actual AI benchmark pending |
| R18 | Evaluation/simulations | Four labeled cases, deterministic scorer, live runner | Local scorer passes; live accuracy/quality gate pending |
| R19 | Reproducibility/archive | Manifests, Compose, docs, tests, integrity | ZIP integrity tested; original docs, resolved lockfiles and complete live gate missing |

No row with pending mandatory evidence is considered release-verified. Source can contain integration defects that only dependency installation and runtime tests reveal.

## v0.2.1 evidence delta
R09/R13/R14: two added local regression tests pass for atomic approval + queue update, duplicate decisions and database rollback. R15: SDK in-memory trace propagation test passes; actual remote MCP/OTLP collector is not tested. R10: JS tests and syntax parsing pass; Chromium navigation was blocked before UI execution. R07/R12/R19: provider preflight, locked-image verification, independent lock generation and CI gates are implemented but not executed successfully against external services. Original v0.2 source approval remains missing. No mandatory unresolved gate is waived.
