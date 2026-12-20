# AI SRE Workforce — Project Summary for Bitcot

## Project and status
**AI SRE Workforce (v0.2.1 candidate)** is a local, containerized GenAI lab for investigating *simulated* production incidents. It demonstrates agent orchestration, evidence-grounded reports, human approval, observability, and recovery. **Status: source implementation present; release NO-GO / external verification outstanding.** No real infrastructure is changed. Original product specification approval, locked dependency resolution, full integration, live-provider, browser, and Docker checks are unresolved.

## Verified stack and usage
- **Python 3.12 target**, FastAPI, Pydantic, Uvicorn: authenticated incident API, request validation, job lifecycle, health, and timing. Local evidence ran Python 3.13.5, so target-runtime verification is pending.
- **LangGraph + SQLite checkpointer:** staged workflow, conditional escalation, durable interrupt/resume. **LangChain + ChatGroq + Deep Agents:** bounded lead/specialist investigation, tool middleware, structured JSON report. Source is implemented; framework and live Groq checks are skipped/unverified in this environment.
- **MCP Python SDK:** scoped read-only stdio server/client for logs, metrics, and deployments, with evidence validation and tracing. Implemented in source; protocol integration test skipped because MCP is not installed.
- **SQLite** business ledger and separate graph checkpoint; transactional approval/effect receipts and idempotency for simulated remediation. No PostgreSQL or vector database found.
- **React 18, Vite, Tailwind, nginx:** incident dashboard and trace/evaluation views; 2 JS tests pass, but production build and browser E2E are unverified.
- **Docker Compose** and Python/frontend Dockerfiles define deployment, health checks, persistence, loopback UI binding, non-root backend and dropped capabilities. Docker engine unavailable; builds/startup unverified. Optional OpenTelemetry OTLP exporter is implemented, external collector unverified.
- **Git:** repository includes `.git` metadata; no hosting/CI execution evidence. GitHub Actions release workflow is present but has not run. AWS integration/deployment is not present.

## Architecture and workflow
React UI → nginx same-origin proxy → bearer-authenticated FastAPI → SQLite job ledger and single worker → LangGraph persisted workflow. It gathers fixture evidence through isolated MCP stdio calls (sequential baseline or parallel improved mode), filters unsafe evidence, invokes Deep Agents via LangChain/ChatGroq, validates a structured report, records a digest-bound proposal, pauses for a separate approver, then applies an atomic **simulation-only** effect and verifies/escalates. Traces, evaluation, and audit history feed the UI. Model tools have no real remediation, shell, or host filesystem access. SQLite/single-worker/local tokens suit a lab, not horizontal production use.

## Implemented features and engineering achievements
- Role-separated investigator/approver API, input constraints, tenant-scoped operations, immutable proposal digest, policy checks, atomic simulated receipt, and recovery handling.
- Bounded model retries/call budget/timeouts, virtual agent filesystem, tool allowlist, evidence quarantine/citation validation, and explicit uncertainty escalation.
- Persisted graph lifecycle and trace segments; optional W3C context/OTLP; synthetic incident fixtures and deterministic evaluation.
- Test evidence: **18 Python tests passed, 3 skipped** (missing MCP, LangGraph, Groq key); **2 frontend unit tests passed**. Framework/live-provider behavior is not thereby verified.

## Metrics and benchmarks
`reports/synthetic-read-benchmark.json`: 12 synthetic asyncio read samples per mode; median 110.87 ms sequential vs 50.84 ms parallel, **54.15% median reduction**. This excludes model, MCP transport, HTTP, and production traffic; it is not a GenAI or production benchmark. No verified live-agent quality, token-cost, AWS, or production SLO results found.

## Bitcot role alignment and gaps
**Relevant implemented/source-present skills:** Python, FastAPI, LLM integration design (Groq/ChatGroq), RAG-adjacent evidence retrieval and grounding (fixture-backed; no vector retrieval), LangChain, LangGraph, AI agents, MCP, API integration, SQLite, Docker configuration, Git, observability, testing, and approval/security boundaries.

**Partial/unverified:** live LLM execution, framework integrations, end-to-end RAG quality, Docker build/run, CI workflow, release readiness. **Missing from repository:** PostgreSQL, vector database/embeddings, AWS services/deployment, cloud production operations. Do not present these as project experience based on this repo.

## Resume bullets
- Built a Python/FastAPI incident-investigation backend with a persisted LangGraph workflow, LangChain/Deep Agents orchestration, and MCP-based read-only evidence collection across simulated logs, metrics, and deployments.
- Implemented bounded AI-agent execution with structured report validation, evidence citation checks, prompt-injection quarantine, digest-bound human approval, and idempotent simulated remediation using SQLite.
- Added traceable baseline/parallel evidence collection and measured 12 synthetic samples per mode, reducing median simulated read latency from 110.87 ms to 50.84 ms (54.15%); result excludes LLM and production traffic.

## Key source paths
`backend/sre/api.py`, `workflow.py`, `agents.py`, `mcp_client.py`, `mcp_server.py`, `store.py`, `runtime.py`, `policy.py`, `analysis.py`, `tracing.py`, `otel.py`, `benchmark.py`; `backend/tests/`; `backend/requirements.txt`; `backend/Dockerfile`; `compose.yaml`; `frontend/src/main.jsx`; `reports/VERIFICATION.md`; `reports/synthetic-read-benchmark.json`; `docs/ARCHITECTURE.md`, `docs/SECURITY_GOVERNANCE.md`, `docs/ROADMAP.md`.
