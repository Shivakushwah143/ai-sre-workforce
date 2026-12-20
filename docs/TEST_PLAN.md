# Verification plan
- Local regression: `cd backend && python -m pytest -q -rs` (actual result in reports). Includes scope, RBAC, digest tampering, strict approval, duplicate receipt concurrency, recovery, retry limits, trace overlap, secret/injection detection and output checks.
- Actual MCP and LangGraph tests: `tests/test_framework_integration.py`; Graph integration stubs only model/MCP; live test checks real Groq and delegation. Missing dependencies cause explicit skips, not pass.
- Frontend utility: `npm test`; actual build `npm run build`, Playwright `npm run test:e2e` after browser install and Compose launch.
- Docker: build, up, health, verify restart durability before/after approval; validate no effect without approval, inspect duplicate receipt after restart. Check rejection and wrong-action escalation, malformed model output, timeouts, interrupted process recovery and token scopes.
- Live evaluation: `python scripts/live_smoke.py`; inspect trace durations and quality for same fixture/query in both modes. Validate OTLP exporter with collector configured; ensure MCP server span parent matches client span.
- Security: inspect provider request payloads with test instrumentation using synthetic canaries; run dependency vulnerability scans; red-team beyond regex patterns. Do not mark unexecuted gates passed.
