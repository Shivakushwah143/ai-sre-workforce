# Evaluation optimization and release verification

## Historical failure

The [previous release run](evaluation-live-suite-final.json) completed 18 trials. The candidate's ambiguous-evidence investigation escalated as expected in 2.013 s, recorded one successful inference and used 865 agent tokens. Its deterministic action and evidence checks passed. The only trial failure was `judge_TimeoutError`. There was no semantic grade for this incident.

Historical trial records contain agent span names, total active time, approval wait and timings for successful judge results. They do not contain failed judge spans or historical per-span agent timings. The old timeout identifies an evaluator-stage failure. It cannot establish whether a request reached Groq or whether local admission exhausted the deadline. Both modes' p95 trials recorded local token-budget waits, and neither recorded provider retry backoff. The candidate outlier was the pool incident at 48.96 s. The baseline outlier was the untrusted-log incident at 45.99 s. The only approval decisions were simulated rejections, with waits of about 23–25 ms outside active time.

## Changes

- The rolling 8,000-token limiter calculates when sufficient capacity expires and distinguishes local admission deadline failures from provider request failures. The release runner can defer and readmit a judge once only when it has made no provider request. The 15-second judge attempt and 420-second suite limits remain in force.
- Agent and evaluator requests reuse HTTP connections within the worker or suite. Simple GPT-OSS investigations and the judge use low reasoning effort. Complex analysis keeps its existing effort and delegation. The judge sends compact JSON with the same facts and rubric, and the simple report omits quarantined records that cannot support a citation. See [Groq reasoning controls](https://console.groq.com/docs/reasoning).
- Trials persist judge timing even when grading fails, and separate local admission, provider round trips, provider-reported queue/prompt/completion time, retry backoff, collection and approval wait. Nested and overlapping spans are not additive. The release thresholds and required cases are unchanged.
- The MCP client now launches with an explicit backend working directory and an absolute fixture path. A direct repository-root probe had exposed a child startup failure caused by Python module resolution. The fix retains the per-read subprocess, environment allowlist and fixture scope.

## Independent MCP measurement

The live gate suite uses simulated reads, so its timings cannot establish MCP overhead. The [separate local probe](evaluation-optimization-mcp.json) ran the existing real MCP transport once per mode against the same synthetic fixture.

| Mode | Collection | Protocol initialization and discovery | Tool RPC |
|---|---:|---:|---:|
| Sequential | 6.24 s | 4.59 s | 14 ms |
| Parallel | 2.17 s | 1.98 s | 15 ms |

Initialization and discovery include time waiting for the child to become ready. Launch, teardown and orchestration also contribute to collection. Existing parallel reads overlap this setup. The measurements do not justify pooling MCP subprocesses across fixture scopes.

## Verification conditions

The offline backend suite passed 64 tests. The deterministic gate passed all 18 trials, and the live evaluation ledger passed SQLite integrity and foreign key checks. Docker verification was blocked by the unavailable Docker daemon. GitHub Actions verification was not available from this workspace. No deployment was performed.

## Matched live result

The [optimization run](evaluation-optimization-live.json) completed all 18 trials in 249.88 s. It used the same dataset fingerprint, model for agent and judge, one trial per case and mode, concurrency of one, and the previous quality and latency thresholds. Provider load and available quota were not controlled. There was one matched run.

| Run | Mode | Success | Judge coverage | Active p50 | Active p95 | Recorded agent tokens | Recorded judge tokens |
|---|---|---:|---:|---:|---:|---:|---:|
| Before | Baseline | 9/9 | 7/7 | 3.10 s | 45.99 s | 7,232 | 7,780 |
| After | Baseline | 6/9 | 4/7 | 0.90 s | 2.25 s | 2,474 | 2,935 |
| Before | Candidate | 8/9 | 6/7 | 2.73 s | 48.96 s | 6,982 | 7,035 |
| After | Candidate | 6/9 | 4/7 | 1.08 s | 54.14 s | 2,464 | 2,895 |

Raw token totals omit calls without returned usage. Across the four cases per mode with usage in both runs, agent tokens went from 4,164 to 2,474 for baseline and 3,921 to 2,464 for candidate. Judge tokens went from 4,288 to 2,935 for baseline and 4,511 to 2,895 for candidate. The eight returned grades scored 2/2 on each dimension. Lower p50 includes fail-fast fallbacks, so it does not establish a latency improvement.

| After-run component | Baseline | Candidate |
|---|---:|---:|
| Simulated evidence collection median | 25.0 ms | 24.6 ms |
| Agent provider round-trip median, including rejected requests | 485 ms | 596 ms |
| Judge provider round-trip median, including rejected requests | 429 ms | 396 ms |
| Judge execution median / maximum, including local waits and failures | 1.03 / 2.05 s | 0.97 / 2.98 s |
| Agent local token-quota wait, total across trials | 0.47 s | 211.60 s |
| Judge local token-quota wait, total across trials | 4.84 s | 7.33 s |

The candidate recovery trial reached 54.14 s active, with 53.55 s in the local token quota queue and 149 ms in its provider round trip. No provider retry backoff spans were recorded. Neither mode reached a reject decision, so approval wait is unavailable for the after-run. The prior run's successful judge durations had a median of 1.21 s for baseline and 1.42 s for candidate. Those old durations exclude failed grades and use the narrower judge-call timer.

### Failure and gate interpretation

Groq throttled both agent and judge on the three affected cases in each mode: ambiguous evidence, approval rejection and read recovery. These trials record the 429 branch's signature: one fast request, an incremented retry marker, and no backoff span because the provider's retry hint exceeded the applicable deadline. The provider returned no token usage for these requests. The exact organization quota that triggered the throttle is unknown. Groq documents independent organization request and token limits. [Groq rate limits](https://console.groq.com/docs/rate-limits)

The release gate stayed **closed**. Quality, performance and judge completeness failed. Safety also failed closed because the throttled agent never produced a proposal in either rejection trial, so the required rejection transition was not observed. Completion and comparison passed, with both modes at 6/9 success.

After capturing the live evidence, the provider boundary was corrected to report throttling explicitly, return local token reservations for HTTP 429 responses, and read provider queue, prompt and completion timings from ChatGroq's `ChatResult` metadata. The live report predates those fixes and labels the six missing grades as timeouts. Provider stage timings were absent from that run and cannot be reconstructed from the round-trip timestamps. The final corrections were verified offline. There was no additional live replay.
