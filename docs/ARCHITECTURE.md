# Solution architecture
```
Browser (React/Tailwind) -> nginx same-origin proxy -> FastAPI
    -> authenticated scope and request validation -> SQLite job ledger
    -> single durable worker -> LangGraph (graph.sqlite)
       -> collect evidence -> isolated MCP stdio subprocesses
       -> Deep Agents -> LangChain ChatGroq -> Groq API
       -> JSON report -> deterministic guardrails -> proposal ledger
       -> interrupt -> independent approval endpoint -> resume
       -> simulation transaction + receipt -> verify/escalate
    -> trace ledger / evaluation / audit -> UI polling
    -> sampled evaluation ledger -> tool-free Groq judge -> expert review queue
    -> isolated golden-suite runner -> reliability and gate reports -> evaluation dashboard
    -> optional OTel HTTP exporter -> operator-configured collector
```
## Architectural decisions made in this candidate
- Single worker and SQLite with OS file lock; suitable for this local lab, not a horizontal production deployment. Separate checkpoint and business ledgers; reconciliation handles approval-to-resume crash window, idempotent effects handle commit-to-checkpoint crash window. Model calls may repeat after failure, not exactly-once.
- Stdio MCP subprocess per scoped read (including protocol overhead); no public MCP listener. Parallel reads use asyncio inside LangGraph's collection node. Lead and specialist agents are nested within the outer graph, not independently authorized processes.
- Groq model candidate GPT-OSS 20B with separate JSON-mode final request. Model budget 24 attempts per investigation invocation, max 2 attempts per transient model call, 150-second agent wall time, 48 graph recursion limit for agent. Outer job has 3 claims. Repeated resumes can consume more tokens across invocations.
- Local role tokens, separate principals, same-origin loopback UI, no real infrastructure effects. Replace with SSO/identity lifecycle and service auth for enterprise deployment.
- Persist actual monotonic spans on completion; approval/resume has separate segments, correlated by incident. Optional W3C propagation to MCP. No claim to decompose provider internals beyond reported metadata.
- Original seven architectural improvements are unavailable; these are candidate decisions, not a claim they reproduce those seven.

The evaluation worker shares the existing process lock and stores jobs, evidence snapshots, grades, review history and suite trials in additive SQLite tables. Reviewer tokens carry a dedicated evaluation role. A suite uses disposable checkpoint and incident databases, while its metrics and gate results go into the operator-selected ledger. See [evaluation protocol and commands](EVALUATION.md).
