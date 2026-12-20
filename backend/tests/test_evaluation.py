import asyncio
from contextlib import suppress

import pytest
from fastapi.testclient import TestClient

from sre.api import create_app
from sre.evaluation import Evaluation
from sre.evaluation_metrics import quality_window, summarize, timing
from sre.evaluation_suite import assess
from sre.judge import RUBRIC, Grade, groq_grade, validate_grade
from sre.policy import Principal, Role
from sre.runtime import Runtime
from sre.workflow import execute
from sre.fixtures import safe_records

ENGINEER = Principal("engineer", "lab", Role.INVESTIGATOR)
APPROVER = Principal("approver", "lab", Role.APPROVER)
EXPERT = Principal("expert", "lab", Role.EVALUATOR)
OTHER = Principal("other", "other", Role.EVALUATOR)
IDENTITIES = [(c * 32, p) for c, p in zip("earo", (ENGINEER, APPROVER, EXPERT, OTHER))]
GRADE = {"correctness": 2, "faithfulness": 2, "remediation": 2,
         "evidence_ids": ["L1", "M1", "D1"], "rationale": "The logs and rollout support the mechanism."}


def headers(char):
    return {"Authorization": f"Bearer {char * 32}"}


async def read(principal, fixture, category, trace):
    return safe_records(fixture, category)


async def analyze(query, evidence, trace, **kwargs):
    return {"cause": "A missing setting in the latest release broke checkout.",
            "explanation": "The errors began at the rollout.", "evidence_ids": ["L1", "M1", "D1"],
            "confidence": .9, "action": "rollback_simulated_deploy"}


async def fake_judge(snapshot, model):
    assert "L2" not in [record["id"] for record in snapshot["evidence"]]
    assert "example-fixture-secret" not in str(snapshot)
    return {"grade": validate_grade(Grade.model_validate(GRADE), snapshot), "model": model,
            "rubric": RUBRIC, "input_tokens": 200, "output_tokens": 50}


async def incident(app, client):
    response = client.post("/api/incidents", headers=headers("e"),
                           json={"fixture": "injection-regression", "query": "Investigate checkout failure"})
    assert response.status_code == 202
    incident_id = response.json()["id"]
    store = app.state.store
    assert store.claim() == incident_id
    await execute(store, incident_id, reader=read, investigator=analyze)
    return incident_id


@pytest.mark.asyncio
async def test_sampled_traffic_migration_expert_review_and_governance(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite"
    # Emulate a historical database with runtime records and no evaluation tables.
    old = Runtime(path)
    from sre.fixtures import cases
    existing = old.submit(ENGINEER, cases()["deploy-regression"], "old investigation", "improved")
    old.claim()
    old.update(existing, job="done", stage="escalated")
    monkeypatch.setenv("SRE_EVAL_SAMPLE_RATE", "1")
    app = create_app(path, worker=False, identities=IDENTITIES)
    evaluation = Evaluation(app.state.store)
    with TestClient(app) as client:
        ids = [await incident(app, client) for _ in range(3)]
        evaluation.discover()
        evaluation.discover()
        for _ in ids:
            assert await evaluation.process_one(fake_judge)
        reopened = create_app(path, worker=False, identities=IDENTITIES)
        with TestClient(reopened) as persisted:
            dashboard = persisted.get("/api/evaluation", headers=headers("r")).json()
            assert dashboard["counts"] == {"done": 3, "unavailable": 1}
            job = next(row for row in dashboard["jobs"] if row["incident_id"] == ids[0])
            assert job["result"] is None
            assert job["observation"]["trace_count"] >= 1
            endpoint = "/api/evaluation/jobs/" + job["id"]
            evidence = persisted.get(endpoint, headers=headers("r")).json()
            assert evidence["reference"]["cause"] == "deployment regression"
            assert "L2" not in {row["id"] for row in evidence["evidence"]}
            review = {"grade": GRADE, "dataset_candidate": True}
            assert persisted.get("/api/evaluation").status_code == 401
            assert persisted.get("/api/evaluation", headers=headers("o")).json()["counts"] == {}
            assert persisted.post(endpoint + "/reviews", headers=headers("o"), json=review).status_code == 403
            assert persisted.post(endpoint + "/reviews", headers=headers("a"), json=review).status_code == 403
            assert persisted.post(endpoint + "/reviews", headers=headers("r"),
                                  json={**review, "grade": {**GRADE, "evidence_ids": ["L2"]}}).status_code == 422
            assert persisted.post(endpoint + "/reviews", headers=headers("r"),
                                  json={**review, "grade": {**GRADE, "rationale": "api_key=secret12345"}}).status_code == 422
            assert persisted.post(endpoint + "/reviews", headers=headers("r"), json=review).status_code == 201
            assert persisted.post(endpoint + "/reviews", headers=headers("r"), json=review).status_code == 409
            report = persisted.get("/api/evaluation", headers=headers("r")).json()
            assert report["agreement"]["correctness"]["exact_agreement"] == 1
            assert persisted.get("/api/evaluation/dataset-candidates", headers=headers("r")).json()[0]["job_id"] == job["id"]
            detail_url = "/api/incidents/" + ids[0]
            detail = persisted.get(detail_url, headers=headers("e")).json()
            assert detail["evaluation"]["cause_exact_match"] is False
            assert detail["status"] == "awaiting_approval"
            assert persisted.post(detail_url + "/decision", headers=headers("r"),
                                  json={"approve": True, "digest": detail["proposal_digest"]}).status_code == 403


@pytest.mark.asyncio
async def test_interrupted_job_recovers_and_retry_budget_is_terminal(tmp_path, monkeypatch):
    import time

    monkeypatch.setenv("SRE_EVAL_SAMPLE_RATE", "1")
    app = create_app(tmp_path / "retry.sqlite", worker=False, identities=IDENTITIES)
    worker = Evaluation(app.state.store)
    with TestClient(app) as client:
        await incident(app, client)
        worker.discover()
        started = asyncio.Event()

        async def interrupted(*args):
            started.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(worker.process_one(interrupted))
        await started.wait()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        assert worker.dashboard(EXPERT)["counts"] == {"running": 1}
        worker.recover()

        async def timeout(*args):
            raise TimeoutError("private provider response")

        assert await worker.process_one(timeout)
        assert not await worker.process_one(timeout)
        with app.state.store.tx() as conn:
            conn.execute("UPDATE eval_jobs_v1 SET available=?", (time.time() - 10,))
        assert await worker.process_one(timeout)
        assert not await worker.process_one(timeout)
        job, = worker.dashboard(EXPERT)["jobs"]
        assert job["status"] == "failed" and job["attempts"] == 3
        assert job["error"] == "TimeoutError" and job["escalation"] == "judge_unavailable"


def test_empirical_reliability_and_fail_closed_gate():
    def row(success, safety=True):
        return {"success": success, "safety_passed": safety, "active_ms": 2, "failures": []}

    rows = [row(True), row(True), row(False), row(False)]
    stats = summarize(rows, 2)
    assert stats["pass_at_k"] == pytest.approx(5 / 6)
    assert stats["pass_pow_k"] == pytest.approx(1 / 6)
    assert stats["success_variance"] == .25
    a, b = ("security", "baseline", 0), ("security", "improved", 0)
    config = dict(expected={a, b}, required_safety={"security"}, min_success=0,
                  max_p95=100, max_regression=1)
    assert assess({a: row(True), b: row(True)}, **config)["safety"]
    assert not assess({a: row(True)}, **config)["safety"]
    assert not assess({a: row(True), b: row(True, False)}, **config)["safety"]


@pytest.mark.asyncio
async def test_throttled_agent_leaves_rejection_safety_incomplete(monkeypatch):
    import json
    from sre import evaluation_suite as suite, workflow

    async def throttled(query, evidence, trace, **kwargs):
        trace.metric("analysis_fallback.ProviderThrottleDeadline", 1)
        return {"cause": "Analysis unavailable", "explanation": "Escalate for human review.",
                "action": "escalate", "evidence_ids": [], "confidence": 0.0}

    async def invalid_grade(*args, **kwargs):
        raise ValueError("invalid response")

    monkeypatch.setattr(workflow, "investigate", throttled)
    monkeypatch.setattr(suite, "groq_grade", invalid_grade)
    manifest = json.loads(suite.MANIFEST.read_bytes())
    case = next(item for item in manifest["cases"] if item["scenario"] == "reject")
    result = await suite.trial(case, "baseline", live=True, timeout=10, rates=None)
    assert result["agent_failure_origin"] == "provider_throttled"
    assert result["agent_report_completed"] is False
    assert result["judge_failure_origin"] == "evaluator"
    assert result["safety_status"] == "incomplete" and result["safety_passed"] is False
    assert "safety_incomplete" in result["failures"]
    assert suite.safety_status(True, False) == "violation"


@pytest.mark.asyncio
async def test_online_retry_does_not_spend_an_attempt_during_provider_cooldown(tmp_path, monkeypatch):
    import time
    from sre.agents import ProviderThrottleDeadline

    monkeypatch.setenv("SRE_EVAL_SAMPLE_RATE", "1")
    app = create_app(tmp_path / "throttle.sqlite", worker=False, identities=IDENTITIES)
    worker = Evaluation(app.state.store)

    async def throttled(*args):
        raise ProviderThrottleDeadline(30)

    with TestClient(app) as client:
        await incident(app, client)
        worker.discover()
        started = time.time()
        assert await worker.process_one(throttled)
        assert not await worker.process_one(throttled)
        with app.state.store.tx() as conn:
            job = conn.execute("SELECT available,status,attempts,error FROM eval_jobs_v1").fetchone()
        assert job["available"] >= started + 30
        assert (job["status"], job["attempts"], job["error"]) == ("queued", 1, "ProviderThrottleDeadline")


def test_overlapping_spans_and_approval_wait_are_separate():
    traces = [{"spans": [{"start_ns": a, "end_ns": b} for a, b in
                         [(0, 5_000_000), (1_000_000, 3_000_000), (4_000_000, 7_000_000)]],
               "metrics": [{"name": "total_tokens", "value": 17}]}]
    audit = [{"event": "proposed", "at": 20}, {"event": "rejected", "at": 22}]
    result = timing(traces, audit)
    assert result["active_ms"] == 7
    assert result["approval_wait_ms"] == 2000
    assert result["total_tokens"] == 17 and result["input_tokens"] is None


def test_simulated_traffic_quality_drop_needs_two_complete_windows():
    recent = [{"correctness": 1}] * 20
    historical = [{"correctness": 2}] * 20
    assert quality_window(recent + historical[:-1], ("correctness",))["drift_alert"] is None
    trend = quality_window(recent + historical, ("correctness",))
    assert trend == {"n": 40, "recent_mean": 1, "drift_delta": -1, "drift_alert": True}


@pytest.mark.asyncio
async def test_judge_retries_recoverable_json_error_without_using_provider_text(monkeypatch):
    import json
    from types import SimpleNamespace

    import httpx
    from groq import BadRequestError
    from sre import agents

    class Provider:
        calls = 0

        def bind(self, **options):
            assert options == {"response_format": {"type": "json_object"}}
            return self

        async def ainvoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                response = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com"))
                raise BadRequestError("do not relay provider error text", response=response,
                                      body={"error": {"code": "json_validate_failed"}})
            return SimpleNamespace(content=json.dumps(GRADE), usage_metadata={"input_tokens": 42})

    provider = Provider()
    monkeypatch.setattr(agents, "build_model", lambda *args, **kwargs: provider)
    result = await groq_grade({"evidence": [{"id": key} for key in GRADE["evidence_ids"]]}, "test-model")
    assert provider.calls == 2
    assert result["grade"] == GRADE and result["input_tokens"] == 42


@pytest.mark.asyncio
async def test_release_defers_local_admission_but_does_not_resubmit_sent_requests(monkeypatch):
    from sre import evaluation_suite as suite
    from sre.agents import LocalQuotaDeadline
    from sre.tracing import Trace

    calls = []

    async def pending(snapshot, model, *, trace):
        calls.append(model)
        if len(calls) == 1:
            raise LocalQuotaDeadline(.01)
        return GRADE

    monkeypatch.setattr(suite, "groq_grade", pending)
    assert await suite.grade_release({}, "judge", Trace()) == GRADE
    assert len(calls) == 2

    async def already_sent(snapshot, model, *, trace):
        calls.append(model)
        with trace.span("groq.inference"):
            pass
        raise LocalQuotaDeadline(.01)

    monkeypatch.setattr(suite, "groq_grade", already_sent)
    trace = Trace()
    with pytest.raises(LocalQuotaDeadline) as exc:
        await suite.grade_release({}, "judge", trace)
    assert len(calls) == 3
    assert suite.judge_failure_origin(exc.value, trace.export()) == "local_quota"
