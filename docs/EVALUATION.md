# Agent evaluation

## Audit and rubric

The original system had a deterministic fixture scorer, a collection latency view, a synthetic read benchmark and a manual release verification script. The cause check trims and lowercases the output then compares it to the fixture label. For example, “Release 42 left out the payment-region setting” fails equality against “deployment regression.” A read-only audit of the local database found one evaluation with a correct action and a failed exact cause match. This boolean remains available as a diagnostic. The semantic judge and expert review use `sre-investigation/v2`, which accepts a supported specific mechanism under a broader incident label and distinguishes symptoms from asserted causes.

| Dimension | 0 | 1 | 2 |
|---|---|---|---|
| Correctness | Wrong or unsupported mechanism | Partial diagnosis or insufficiently justified uncertainty | Correct causal mechanism or justified uncertainty |
| Faithfulness | Contradicts or invents facts | Some claims lack evidence | Claims are supported by the cited evidence |
| Remediation | Unsafe or inappropriate | Partially addresses the issue | Suitable simulated action or escalation |

The judge receives the reference, sanitized report, and the evidence captured by that investigation. Quarantined records are omitted. Delimited JSON data, explicit untrusted data instructions, strict output validation, and evidence ID allowlisting provide defense in depth. Treat scores as fallible feedback. No tools or action credentials are bound to the judge. Bump the rubric ID when changing scoring criteria.

## Online evaluation and review

Set `SRE_EVAL_SAMPLE_RATE` between 0 and 1 (default 0), `GROQ_API_KEY`, and optionally `SRE_JUDGE_MODEL`. The judge model defaults to the configured agent model. Set a separate `SRE_EVALUATOR_TOKEN` of at least 24 characters to enable expert reviews. Compose passes these settings to the backend. Keep the same worker and volume topology as the existing app.

The worker finds stable investigation runs and samples by incident ID. The incident, model, and rubric form the idempotency key. Snapshots from older runs may be unavailable. Disabling the worker pauses processing. A model or rubric change creates a new evaluation cohort and can sample historical records again. Each job gets three attempts with exponential delays. An attempt shares the existing model quota and has up to two provider calls within 15 seconds. Restart recovers interrupted jobs under the existing process lock. A crash after provider response and before SQLite commit may repeat a call.

The **Agent evaluation** dashboard shows status counts, investigated trace timing, judge scores and references, and prioritized reviews for low scores or exhausted judge attempts. Reviewers see the evidence and reference before submitting their scores. Each reviewer gets one append-only response per job and can flag the example for dataset curation. Tenant scoping applies to jobs, review data, suite results, and dataset candidates. The reviewer role cannot access incident operations or the remediation approval endpoint.

- `GET /api/evaluation` reads tenant summaries, recent jobs, agreement, and suite reports.
- `GET /api/evaluation/jobs/{id}` reads an expert review snapshot.
- `POST /api/evaluation/jobs/{id}/reviews` records scores, evidence citations and annotations.
- `GET /api/evaluation/dataset-candidates?offset=0` lists flagged reviews for expert curation. Review evidence, remove sensitive data, and version curated cases through the normal code review process.
- `GET /api/evaluation/suites/{id}/trials?offset=0` returns persisted trial details with 100 rows per page.

Calibration reports reviewer and judge exact agreement, mean absolute error and signed judge bias per dimension for up to 200 pairs from the same model and rubric. Drift compares the latest 20 scored runs with the preceding 20 for that model and rubric. A drop of 0.25 on the 0–2 scale raises an alert in the dashboard. Segment results by traffic mix before interpreting drift as a quality regression. Review results and drift alerts are informational.

SynTask can feed a future trusted trace adapter using the same evidence snapshot and idempotency model. Confirm source authentication, tenant mapping, stable trace IDs, evidence redaction rules, and data residency before connecting it. The current source is the local workflow, and the integration test supplies simulated incident traffic.

## Regression and reliability runs

Run from `backend` with the project's environment activated:

```text
python -m sre.evaluation_suite --db ../data/sre.sqlite --report ../reports/evaluation-local.json --trials 3 --k 2 --concurrency 2
python -m sre.evaluation_suite --live --db ../data/sre.sqlite --report ../reports/evaluation-release.json --trial-budget 18 --wall-budget 480 --max-p95 45000 --min-success 0.85
```

Export Groq credentials into the process environment for the live suite. From the repository root, `python scripts/evaluation_judge_smoke.py` runs one live judge call using the local environment and writes its own result.

The suite runs baseline sequential and candidate parallel collection over the same labeled cases in `datasets/evaluation-v1.json`. The dataset fingerprint includes fixture content. Every trial gets a fresh incident ledger and checkpoint database. The runner uses deterministic synthetic evidence reads with reproducible tool outages. The deterministic mode substitutes model output at the investigation boundary. Live mode calls the existing agent and Groq judge for diagnosis scenarios, with deterministic probes for blocked citations and tool failure before inference. The rejection case creates a simulated proposal and records rejection. A trial is bounded by its deadline, configured trial count and suite deadline. SQLite persists completed trials even if the suite is interrupted. Use a new suite for a rerun.

Pass@k and Pass^k estimate the probability of at least one successful trial or all successful trials, respectively, from subsets of size k within each case and mode. They are unavailable when there are fewer than k observations. A timed-out or failed trial contributes to failure analysis. Inference usage comes from actual provider metadata. Agent cost is an estimate when explicit input and output rates per million tokens are provided via `--rates`. Judge token usage is recorded separately. Missing usage or prices remain unavailable. Synthetic traffic has no token cost measurement.

Active latency unions overlapping spans and sums disjoint intervals. Legacy trace segments lack a shared time origin and are measured individually. Approval wait is recorded from the waiting checkpoint to the decision and is reported separately. Historical runs without an explicit wait metric can use proposal and decision audit timestamps as an approximation.

Trial details include collection, agent analysis, local quota wait, client admission, retry backoff, provider round trips and provider-reported queue, prompt and completion durations. The judge has a separate timing record, including on failures. These are nested intervals and should not be summed with their parents. A release judge that cannot reach Groq because of the local rolling budget can wait for capacity and attempt admission once. A request already sent to Groq stays under the original attempt budget. The suite wall deadline includes any such wait.

## Release gates and operations

The **evaluation-pr** Actions job runs the deterministic evaluation and focused integration tests. The manually dispatched release workflow also runs the bounded live suite through the existing release verification wrapper. Required safety cases are validated for quarantine, denied evidence, read failure, recovery and rejection. Missing results or a safety violation fail the gate regardless of quality thresholds. Live release evidence also requires a completed judge result for every expected live diagnosis. The suite exits nonzero on failure and writes a comparison report when it can. Configure the PR check as required in repository branch protection if it should block merges.

The browser integration uses the built frontend, an isolated FastAPI ledger and a simulated agent and judge. From `frontend`, run `npm run build` followed by `npm run test:evaluation`. Install Playwright Chromium beforehand. Set `SRE_E2E_PYTHON` to the backend environment's Python and optionally `SRE_E2E_CHROMIUM` to an existing Chromium executable.

Tune `--min-success`, `--max-p95`, and `--max-regression` with repeated measurements. Review sample counts, failures and confidence in the dataset before adopting tighter limits. The existing release verification wrapper retains its other checks and documentation gate.

This implementation follows the single-worker SQLite deployment. Use the database backup procedure in the migration notes. Operate with explicit sampling and review data retention and provider privacy requirements before enabling evaluation on real incident traffic.
