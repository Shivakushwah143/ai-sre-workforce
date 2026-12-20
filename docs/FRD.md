# Functional requirements
FR-01 Authenticate via distinct server-configured role tokens; reject missing, invalid or duplicate credentials. Tenant scope checked for every incident operation.
FR-02 List allowed synthetic fixtures; submit validated query and baseline/improved mode; enqueue atomically and return incident ID.
FR-03 LangGraph detect → gather → analyze → propose → approval interrupt → remediate → verify, with conditional escalate/reject. Use persistent SQLite checkpointer, stable thread ID and bounded job claims.
FR-04 Collect logs, metrics and deployment evidence via MCP initialize/discover/call. Scope server to fixture, quarantine suspected injection and redact known credentials. Baseline serial reads; improved independent reads in parallel.
FR-05 Deep Agents leader and three specialists plan/delegate over safe evidence, virtual files only; ChatGroq metered call boundary, bounded calls/timeouts, structured JSON/Pydantic final report.
FR-06 Validate known evidence IDs, independent source corroboration, action allowlist, minimum confidence and no recognized unsafe output. Confidence is model-reported, not calibrated. Invalid report fails safely.
FR-07 Bind action, incident, service, tenant and revision to proposal digest. Only independent authorized approver can decide. Resume graph from durable decision. No model may grant approval.
FR-08 Remediate simulation transactionally; persist receipt and audit, deduplicate on replay, verify simulated health, escalate mismatch.
FR-09 UI lists incidents, detailed status, report, approval, retry, nested spans, duration, errors, metrics, evaluation and audit history. No fabricated values while pending.
FR-10 Benchmark by collection mode and fixture; retain raw samples and label scores. Live matched runner reports failures. API supplies median and p95; sample size and mode visible.
FR-11 Docker Compose starts backend/frontend, mounts persistence, isolates backend and passes secrets at runtime. Optional OTLP export.
