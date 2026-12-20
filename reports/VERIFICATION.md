# Verification evidence — v0.2.1 source candidate

Release gate: **NO-GO / external verification outstanding.** The archive contains the end-to-end source with release-verification improvements, not a certified working release.

## Current actual checks

- `reports/checkpoint-03/release-gates/local_python.txt`: 22 Python tests passed; 3 skipped (missing MCP, LangGraph and Groq key). Four new tests cover approval transaction concurrency, forced rollback, OpenTelemetry SDK context propagation with an in-memory exporter, and gate skip/redaction behavior.
- `reports/checkpoint-03/release-gates/frontend_unit.txt`: 2 JS tests passed. `jsx-static.txt`: JSX and JS syntax parsed by TypeScript, no React build claimed.
- `reports/checkpoint-03/browser-api.txt`: Chromium navigation to locally launched FastAPI blocked by administrator policy. Browser E2E remains unverified.
- `reports/checkpoint-03/release-gates/gates.json`: actual full-runner output in offline mode. Nonzero exit is expected here because mandatory gates remain blocked. Python/npm resolver logs preserve the reasons.
- Python compileall and static YAML validation passed; not Docker Compose CLI validation.
- Historical reports and synthetic benchmark from earlier checkpoints retained; no new live AI benchmark or production claim.

## Outstanding gates and how to execute

Run `python scripts/release_verify.py --full` from the extracted directory on a Python 3.12, Node 22, uv, Docker Compose host with network access. Alternatively push to a private repository and run the included manually triggered GitHub Actions workflow after setting the repository's `GROQ_API_KEY` secret. This workflow is source only and has not run here. It uploads genuine locks and reports even on failure. Groq capability preflight and model/agent calls incur API quota. Tests use synthetic data and disposable simulated state only. The script uses isolated random Compose project names, port 18080 by default, separate random test role tokens, and removes only the test project's disposable volume. A missing key does not prevent registry resolution or container startup checks.

Original approved 13-file v0.2 document package and seven decisions must be reconciled separately; reconstructed docs are not original approval. See `docs/ACCEPTANCE_MATRIX.md`, `docs/EXECUTION_LEDGER.md`, and `reports/checkpoint-03/ENVIRONMENT.md`. A release decision requires actual successful reports, code fixes for any discovered defects, and source approval. The runner intentionally returns nonzero while that approval is missing.
