# AI SRE Workforce — v0.2.1 implementation candidate

A local, containerized applied-AI engineering laboratory for production incident investigation. Real LangChain/Groq inference, LangGraph lifecycle/checkpointing, Deep Agents planning/delegation, MCP protocol reads, deterministic guardrails and simulated remediation are represented in source. React/Tailwind provides an incident workspace and measured trace dashboard. **Release status: NO-GO / external verification outstanding.** Do not deploy as a production security boundary. No actual infrastructure is modified.

## Quick start (Docker Desktop or Docker Engine + Compose v2, Python 3)

From this extracted directory:

```sh
python scripts/init_env.py
```

Edit `.env`, set `GROQ_API_KEY` to your own key; keep the generated two distinct tokens. Default `GROQ_MODEL=openai/gpt-oss-20b` is a candidate supporting tool calling and JSON mode, not live-verified. Do not commit `.env`.

```sh
docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

Open http://localhost:8080. Log in with `SRE_ENGINEER_TOKEN` from `.env`, choose a fixture, submit a query, and watch the incident update. Once approval is requested, use **Switch identity** and the separate `SRE_APPROVER_TOKEN`; approve or reject the exact proposed action. Approval changes simulated state only. Review evidence IDs, evaluation, spans, timings, errors, token counts and audit history. Try both collection modes on the same fixture/query; compare the Performance & evaluation tab. A failure is shown as failed, not a fabricated report. Resume eligible failed jobs from the last durable graph checkpoint (three worker claims maximum across initial run, recovery and approval continuation). The named volume stores the ledger and graph database across restarts. `docker compose down` retains the volume; `down -v` deletes it and should be avoided if preserving history.

The UI is bound to loopback, with a same-origin reverse proxy. API and MCP are not exposed to the host. The two bearer tokens are local-lab identities, not enterprise SSO. Use separate human operators for a real approval boundary. No provider credentials in the browser or MCP tool arguments. Do not enter real logs, credentials or confidential data; fixtures are synthetic.

## Validation

```sh
# Actual end-to-end smoke/evaluation and matched performance samples (uses Groq quota)
python scripts/live_smoke.py
# Local Python tests (after installing backend/requirements-dev.txt)
cd backend
python -m pytest -q -rs
# Frontend checks (after resolving/installing npm dependencies)
cd ../frontend
npm install
npm test
npm run build
```

### Full release verification (recommended before claiming completion)

On a network-enabled Linux host or WSL with Python 3.12, Node 22, Docker Compose and uv installed:

```sh
python scripts/release_verify.py --full
```

The runner reads `.env` without printing credentials, creates independent temporary test identities, resolves actual hash-checked Python runtime/dev locks and npm lock, installs locked packages, runs framework tests, checks live Groq capabilities, builds the frontend and Docker images, starts an isolated Compose stack on port 18080, runs HTTP, live AI evaluation, browser and persistence checks, and saves evidence under `reports/release-gates/`. It continues independent checks after failures and returns nonzero while mandatory gates remain unresolved. Set `SRE_VERIFY_PORT` to change the isolated port. It removes only its own disposable test project and volume, not your regular deployment. Missing Groq credentials do not prevent non-AI checks. No real production systems are modified.

For Windows or other machines, the included `.github/workflows/release-verification.yml` can run on GitHub's Linux runner after uploading to a private repository and configuring a `GROQ_API_KEY` Actions secret. Trigger it manually in Actions; it uploads evidence and any real generated locks. The workflow has not been executed here. Do not paste your API key into source code or commit `.env`.

Manual dependency lock generation: `bash scripts/resolve_locks.sh` (Python and frontend resolve independently). Use `SRE_REQUIRE_LOCKS=1` with Docker Compose for strict locked builds. The quick-start candidate supports direct-pin builds if locks are missing; those builds are not reproducible until locks are generated. Browser E2E source is in `frontend/e2e`; set role tokens and use `npm run test:e2e` with a running stack and installed Chromium. Actual local evidence is under `reports/checkpoint-03/`. The original source-of-truth package and full external checks remain unresolved, so the release runner deliberately returns nonzero until documentation approval is reconciled. See `reports/VERIFICATION.md` for details.

## Agent evaluation

Open **Agent evaluation** to inspect sampled investigations, expert reviews, calibration, reliability results and release gates. The judge is opt-in through `SRE_EVAL_SAMPLE_RATE`. Set a distinct `SRE_EVALUATOR_TOKEN` for expert review access.

Run the golden suite from `backend`:

```bash
python -m sre.evaluation_suite --db ../data/sre.sqlite --report ../reports/evaluation-local.json --trials 3 --k 2 --concurrency 2
```

The operator guide covers [rubrics, credentials, budgets, release gates and recovery](docs/EVALUATION.md).

## Architecture

React → nginx → FastAPI authenticated API → durable SQLite job ledger → LangGraph (SQLite checkpointer) → evidence collection over real MCP stdio → Deep Agents (LangChain/ChatGroq, virtual StateBackend) → separate JSON-mode report and deterministic validation → proposal and graph interrupt → independent approval → transactional simulation effect and receipt → verification/escalation. All model-facing tools are read-only or virtual planning/context tools; no shell access. Trace segments are persisted as completed spans with incident correlation. Optional OTLP HTTP export uses `OTEL_EXPORTER_OTLP_ENDPOINT` and W3C context propagation across MCP; not verified here.

## Source-of-truth caveat

Original approved 13 Markdown documents and seven improvements were unavailable. The documentation here is reconstructed from the explicit master instruction and conversation and cannot be represented as the original approved v0.2. No known mandatory scope item was intentionally removed. See `docs/ACCEPTANCE_MATRIX.md` and `docs/EXECUTION_LEDGER.md` for precise evidence and limitations. This archive is an end-to-end source candidate, not a certified working release.
