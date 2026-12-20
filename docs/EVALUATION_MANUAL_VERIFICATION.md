# Manual evaluation verification in PowerShell

Run from the repository root using the existing backend virtual environment. These commands write fresh evidence and apply the existing 85% success floor, 45-second active p95 limit, zero allowed candidate success regression, and mandatory safety checks. Run the canary first. A throttle or timeout is a failed verification with useful evidence. Check the provider's account limits before scheduling another live run.

## 1. Targeted offline tests

```powershell
$python = (Resolve-Path '.venv/Scripts/python.exe').Path
$run = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$reportDir = Join-Path (Resolve-Path 'reports').Path "manual-$run"
New-Item -ItemType Directory -Path $reportDir | Out-Null

Push-Location backend
try {
    & $python -m pytest -q tests/test_agents_rate_limits.py tests/test_evaluation.py
    if ($LASTEXITCODE -ne 0) { throw "Offline tests failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
```

Expected result is a zero exit code. These tests exercise the shared cooldown across callers, numeric and HTTP-date `Retry-After`, compound reset headers, reconciliation after a 429, expired reservations, retry deadlines, persistent retry scheduling, failure classification, and fail-closed safety.

## 2. Live judge canary

```powershell
$canary = Join-Path $reportDir 'judge-canary.json'
& $python scripts/evaluation_judge_smoke.py --report $canary
$canaryExit = $LASTEXITCODE
$canaryResult = Get-Content -LiteralPath $canary -Raw | ConvertFrom-Json
$canaryResult | Select-Object status, model, reason, failure_origin, provider_http_status
$canaryResult.result.grade
if ($canaryExit -ne 0 -or $canaryResult.result.grade.correctness -ne 2 -or
    $canaryResult.result.grade.faithfulness -ne 2 -or $canaryResult.result.grade.remediation -ne 2) {
    throw 'Live canary failed. Review the report before running the full suite.'
}
```

Expected result is `status: completed` with scores of 2 in each dimension and valid evidence references. The canary grades a single synthetic paraphrase within the existing judge deadline and call budget. It reads the existing environment or root `.env` without displaying credentials. A successful canary verifies judge connectivity and grading only.

## 3. Full bounded live release evaluation

```powershell
$liveDb = Join-Path $reportDir 'release-evaluation.sqlite'
$liveReport = Join-Path $reportDir 'release-evaluation.json'
@'
import os
import sys
from pathlib import Path

from scripts.release_verify import read_env

config = read_env()
if not config.get("GROQ_API_KEY"):
    raise SystemExit("GROQ_API_KEY is missing")
for name in ("GROQ_API_KEY", "GROQ_MODEL", "SRE_JUDGE_MODEL", "GROQ_OUTPUT_TOKENS"):
    if config.get(name):
        os.environ[name] = config[name]
os.environ.update(LANGSMITH_TRACING="false", GROQ_WORKFLOW_DEADLINE_SECONDS="65")
sys.path.insert(0, str(Path.cwd() / "backend"))
from sre.evaluation_suite import main
main()
'@ | & $python - --live --db $liveDb --report $liveReport --trials 1 --k 1 --concurrency 1 --trial-budget 18 --wall-budget 480 --timeout 68 --min-success 0.85 --max-p95 45000 --max-regression 0
$liveExit = $LASTEXITCODE
if (Test-Path -LiteralPath $liveReport) {
    $result = Get-Content -LiteralPath $liveReport -Raw | ConvertFrom-Json
    $result | Select-Object status, trial_count, dataset_sha256, agent_model, judge_model
    $result.gates
    $result.failure_classification | ConvertTo-Json -Depth 5
}
if ($liveExit -ne 0) { throw "Release evaluation failed or remains blocked ($liveExit)" }
```

A release pass requires a zero exit code, all 18 trials, all 14 required completed live agent reports and judge results, and every gate set to true. A successful intermediate model request followed by fallback does not satisfy the completed-report gate. The JSON report groups agent and evaluator failures separately. `provider_throttled` identifies a provider rejection or its active cooldown. `local_quota` identifies the process's own token admission limit. Safety reports `passed`, `incomplete` or `violation`. For example, a throttled incident that never reaches the required rejection step is incomplete and still blocks release. Use the SQLite file to inspect individual trials.

The broader release wrapper is an alternative if you also need its dependency, container and live integration checks. It uses Bash, Python 3.12, uv, Node and Docker. It can make additional live calls and currently includes an unresolved documentation approval gate. Use it in place of a repeat of the live suite when appropriate.

```powershell
& $python scripts/release_verify.py --full --report-dir (Join-Path $reportDir 'full-release')
```

## 4. Local Docker verification

Run with Docker Desktop or Docker Engine available. This uses a unique Compose project, dummy access tokens, loopback port 18080, and evaluation sampling disabled. It verifies config, image build, health and HTTP authorization locally. It retains the disposable volume for inspection.

```powershell
$project = "sre-manual-$run"
$dockerEnv = Join-Path $reportDir 'compose-smoke.env'
$engineer = 'e' * 32
$approver = 'a' * 32
$overrides = @{
    GROQ_API_KEY = ''
    SRE_EVAL_SAMPLE_RATE = '0'
    SRE_EVALUATOR_TOKEN = ''
    SRE_ENGINEER_TOKEN = $engineer
    SRE_APPROVER_TOKEN = $approver
    SRE_HOST_PORT = '18080'
    SRE_URL = 'http://127.0.0.1:18080'
    OTEL_EXPORTER_OTLP_ENDPOINT = ''
}
$overrides.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" } |
    Set-Content -LiteralPath $dockerEnv -Encoding ascii
$previous = @{}
foreach ($name in $overrides.Keys) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$compose = @('compose', '--env-file', $dockerEnv, '-f', 'compose.yaml', '-p', $project)
$started = $false
try {
    foreach ($name in $overrides.Keys) {
        [Environment]::SetEnvironmentVariable($name, $overrides[$name], 'Process')
    }
    docker info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker engine is unavailable' }
    docker @compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose config failed' }
    docker @compose build
    if ($LASTEXITCODE -ne 0) { throw 'Container build failed' }
    $started = $true
    docker @compose up -d --wait --wait-timeout 120
    if ($LASTEXITCODE -ne 0) { throw 'Compose did not become healthy' }
    $health = Invoke-RestMethod "$env:SRE_URL/health"
    if ($health.status -ne 'ok' -or $health.groq_configured) { throw 'Unexpected health configuration' }
    & $python scripts/container_http_smoke.py
    if ($LASTEXITCODE -ne 0) { throw 'Container HTTP smoke failed' }
} finally {
    try {
        if ($started) { docker @compose down }
    } finally {
        foreach ($name in $previous.Keys) {
            [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
        }
    }
}
```

Expected result is a healthy local stack and `PASS: container HTTP, authorization, injection rejection`. This smoke uses no live inference. A Docker error is separate from the Groq release result.
