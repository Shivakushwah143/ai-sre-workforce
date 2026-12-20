# Agent evaluation verification

## Capability matrix

| Capability | Implementation | Verification |
|---|---|---|
| LLM judge | Versioned rubric, constrained JSON grades, validated references, shared provider budget and persisted results | Live paraphrase smoke, live suite and simulated malformed-response retry |
| Human review | Tenant-scoped review queue, hidden judge score before grading, append-only expert annotations, calibration and dataset candidate list | FastAPI RBAC and negative input tests. Chromium submitted an expert rating and checked persisted calibration after reload |
| Reliability | Fresh SQLite incident and LangGraph checkpoint per trial, bounded concurrency and trial budgets, empirical Pass@k and Pass^k | Worked probability example and 54 simulated trials |
| Regression | Content-fingerprinted golden dataset, matched modes, stage and safety checks, evidence, latency, tokens, optional priced agent cost | Nine cases across infrastructure, uncertainty, tool failure, quarantine, invalid citations, rejection and recovery |
| Release | Deterministic PR workflow, bounded Groq suite and fail-closed safety and result completeness gates | Simulated gates passed. Live results below |
| Online | Sampled trace observations, durable queue, deduplication, bounded retries and restart recovery, drift and human escalation | Three simulated incident jobs with deduplication, simulated interruption and retry exhaustion, and a 40-observation drift test |

## Verification environment

- Windows local workspace. 61 backend tests passed, covering real FastAPI, LangGraph, SQLite and MCP integrations. Model provider behavior is simulated in deterministic tests. The separately executed live Deep Agents check is reported below.
- Two frontend unit tests passed. The Vite production bundle built with `--configLoader runner` to avoid the Windows sandbox restriction on config bundling.
- One Chromium integration test passed against the production bundle and a real, isolated FastAPI and SQLite service using simulated inference.
- Compose configuration validated. The Docker daemon was unavailable. Container image build, container restart and the original Compose-based browser flow were blocked locally. The GitHub Actions workflow was edited in the workspace and has not run on GitHub.
- `pip check` passed. Both evaluation ledgers passed SQLite integrity checks with zero foreign key errors. Tests exercised migration from existing incident data, tenant isolation, role separation, digest approvals, injections, secret-shaped annotations and missing safety results.

## Benchmark evidence

The [deterministic report](evaluation-simulated.json) contains 54 completed trials, 27 per mode. Both modes succeeded on all trials and every per-case Pass@2 and Pass^2 was 1.0.

| Mode | Success | Active p50 | Active p95 |
|---|---:|---:|---:|
| Baseline sequential | 27/27 | 462 ms | 677 ms |
| Candidate parallel | 27/27 | 479 ms | 720 ms |

These times are observations from whole local workflow trials with synthetic reads and simulated inference. Candidate active p95 was higher in this run. The report does not establish a production latency improvement or estimate stochastic model reliability.

The [live paraphrase smoke](evaluation-live-judge.json) returned 2/2 on all three dimensions using GPT-OSS 20B, with 495 input and 486 output tokens. The legacy check rejects the paraphrase because it only compares normalized strings. A local read-only audit found one stored evaluation with a correct action and a failed exact cause match.

The first [live suite](evaluation-live-suite.json) completed all 18 trials, passed safety and failed quality and judge completeness. Each mode succeeded on 4/9 trials. A [second run](evaluation-live-suite-v2.json) with the revised rubric, agent prompt and shared quota succeeded on 8/9 baseline and 9/9 candidate trials. Safety passed, and the missing judge result kept the live gate closed. The revised retry handles the provider's recoverable JSON validation error and shares the original deadline and call budget.

The [final live suite](evaluation-live-suite-final.json) completed all 18 trials. The existing live Deep Agents integration test also passed, using the framework's real delegation and Groq inference path.

| Mode | Success | Active p50 | Active p95 | Agent tokens | Required judge results |
|---|---:|---:|---:|---:|---:|
| Baseline sequential | 9/9 | 3.10 s | 45.99 s | 7,232 | 7/7 |
| Candidate parallel | 8/9 | 2.73 s | 48.96 s | 6,982 | 6/7 |

The final live gate **failed**. One candidate judge timed out, both modes exceeded the 45-second p95 threshold, and candidate success fell below baseline. Safety and the minimum 85% quality threshold passed. Leave the gate closed until the same corpus passes on the intended provider capacity and model configuration. The simulation used no external tool infrastructure or real service traffic.

Agent cost stays unavailable when no rate card is supplied. Live trial token counts come from provider metadata. Deterministic fixtures and one live observation per case and mode limit statistical interpretation.

## Deployment boundaries

The integration follows the existing local, single-worker SQLite architecture. The evaluator role cannot approve remediation, and the suite never runs approved effects. External deployment, live SynTask traffic, container verification, identity lifecycle integration and the existing documentation approval gate remain separate release prerequisites. Dataset flags are reviewed and curated before promotion to golden fixtures.

The follow-up [optimization and release verification report](EVALUATION_OPTIMIZATION.md) documents the critical path investigation and the matched verification run. The archived results above remain the historical baseline.
