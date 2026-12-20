"""SQLite evaluation ledger and sampled incident evaluation worker."""
import asyncio
import hashlib
import json
import logging
import os
import time
import uuid
from .agents import LocalQuotaDeadline, ProviderThrottleDeadline
from .evaluation_metrics import agreement, quality_window, timing
from .judge import DIMENSIONS, RUBRIC, groq_grade, judge_model, validate_grade
from .policy import Denied, Role, sanitize_evidence, suspicious_evidence

LOG = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_jobs_v1 (
    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, incident_id TEXT NOT NULL REFERENCES incidents(id),
    fixture TEXT NOT NULL, rubric TEXT NOT NULL, model TEXT NOT NULL, snapshot TEXT,
    status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, available REAL NOT NULL,
    created REAL NOT NULL, finished REAL, result TEXT, error TEXT, escalation TEXT,
    UNIQUE (incident_id, rubric, model)
);
CREATE INDEX IF NOT EXISTS eval_jobs_pending_v1 ON eval_jobs_v1(status,available);
CREATE INDEX IF NOT EXISTS eval_jobs_tenant_v1 ON eval_jobs_v1(tenant,created);
CREATE TABLE IF NOT EXISTS eval_trace_observations_v1 (
    job_id TEXT PRIMARY KEY REFERENCES eval_jobs_v1(id), payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS eval_reviews_v1 (
    id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES eval_jobs_v1(id),
    actor TEXT NOT NULL, grade TEXT NOT NULL, dataset_candidate INTEGER NOT NULL,
    created REAL NOT NULL, UNIQUE(job_id,actor)
);
CREATE TABLE IF NOT EXISTS eval_suites_v1 (
    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, created REAL NOT NULL,
    status TEXT NOT NULL, report TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS eval_suites_tenant_v1 ON eval_suites_v1(tenant,created);
CREATE TABLE IF NOT EXISTS eval_trials_v1 (
    suite_id TEXT NOT NULL REFERENCES eval_suites_v1(id),
    case_id TEXT NOT NULL, mode TEXT NOT NULL, trial INTEGER NOT NULL,
    result TEXT NOT NULL, PRIMARY KEY(suite_id,case_id,mode,trial)
);
"""


def wire_snapshot(case, report, evidence):
    def clean(value):
        safe = sanitize_evidence(value)
        return "[QUARANTINED]" if suspicious_evidence(safe) else safe

    records = [{"id": row["id"], "source": row["source"], "text": clean(row["text"])}
               for row in evidence if not row["quarantined"]]
    return {
        "reference": {"cause": clean(case["expected_cause"]),
                      "mechanism": clean(case.get("semantic_reference", case["expected_cause"])),
                      "action": case["expected_action"]},
        "report": {"cause": clean(report["cause"]), "explanation": clean(report["explanation"]),
                   "action": report["action"],
                   "evidence_ids": [row["id"] for row in records if row["id"] in report["evidence_ids"]]},
        "evidence": records,
    }


class Evaluation:
    def __init__(self, store):
        self.store = store
        self.model = judge_model()
        self.sample_rate = float(os.getenv("SRE_EVAL_SAMPLE_RATE", "0"))
        if not 0 <= self.sample_rate <= 1:
            raise ValueError("SRE_EVAL_SAMPLE_RATE must be between 0 and 1")
        with store.tx() as conn:
            conn.executescript(SCHEMA)

    def discover(self):
        if self.sample_rate == 0:
            return
        now = time.time()
        with self.store.tx() as conn:
            rows = conn.execute("""
                SELECT r.incident_id,r.fixture,r.stage,s.snapshot,i.tenant
                FROM runs r JOIN incidents i ON i.id=r.incident_id
                LEFT JOIN eval_inputs_v1 s ON s.incident_id=r.incident_id
                WHERE r.job IN ('waiting','done','failed') AND (s.snapshot IS NULL OR EXISTS (
                    SELECT 1 FROM traces t,json_each(t.payload,'$.spans') span
                    WHERE t.incident_id=r.incident_id AND json_extract(span.value,'$.name')='workflow.run'
                )) AND NOT EXISTS (
                    SELECT 1 FROM eval_jobs_v1 e WHERE e.incident_id=r.incident_id
                    AND e.rubric=? AND e.model=?)
                ORDER BY r.created LIMIT 25
            """, (RUBRIC, self.model)).fetchall()
            if not rows:
                return
            for row in rows:
                bucket = int.from_bytes(hashlib.sha256(row["incident_id"].encode()).digest()[:8], "big")
                selected = bucket < self.sample_rate * 2**64
                snapshot = row["snapshot"] if selected else None
                status = "queued" if snapshot else "unavailable" if selected else "skipped"
                job_id = uuid.uuid4().hex
                conn.execute("""
                    INSERT INTO eval_jobs_v1
                    (id,tenant,incident_id,fixture,rubric,model,snapshot,status,available,created,finished,error)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """, (job_id, row["tenant"], row["incident_id"], row["fixture"],
                      RUBRIC, self.model, snapshot,
                      status, now, now, None if snapshot else now,
                      "missing_snapshot" if status == "unavailable" else None))
                if selected:
                    traces = [json.loads(trace[0]) for trace in conn.execute(
                        "SELECT payload FROM traces WHERE incident_id=?", (row["incident_id"],))]
                    audit = conn.execute("SELECT event,at FROM audit WHERE incident_id=? ORDER BY id",
                                         (row["incident_id"],)).fetchall()
                    observation = {**timing(traces, audit), "stage": row["stage"], "trace_count": len(traces)}
                    if not traces:
                        observation["active_ms"] = None
                    conn.execute("INSERT INTO eval_trace_observations_v1 VALUES(?,?)",
                                 (job_id, json.dumps(observation)))

    def recover(self):
        with self.store.tx() as conn:
            conn.execute("""
                UPDATE eval_jobs_v1 SET status=CASE WHEN attempts<? THEN 'queued' ELSE 'failed' END,
                finished=CASE WHEN attempts<? THEN NULL ELSE ? END, error='interrupted',
                escalation=CASE WHEN attempts<? THEN NULL ELSE 'judge_unavailable' END
                WHERE status='running'
            """, (MAX_ATTEMPTS, MAX_ATTEMPTS, time.time(), MAX_ATTEMPTS))

    async def process_one(self, grade=groq_grade):
        now = time.time()
        with self.store.tx() as conn:
            row = conn.execute("""
                SELECT * FROM eval_jobs_v1 WHERE status='queued' AND available<=?
                ORDER BY available,created LIMIT 1
            """, (now,)).fetchone()
            if row is None:
                return False
            conn.execute("UPDATE eval_jobs_v1 SET status='running',attempts=attempts+1 WHERE id=?", (row["id"],))
        result = error = escalation = None
        retry_delay = 2**(row["attempts"] + 1)
        try:
            async with asyncio.timeout(16):
                result = await grade(json.loads(row["snapshot"]), row["model"])
            status = "done"
            if min(result["grade"][key] for key in DIMENSIONS) < 2:
                escalation = "quality_review"
        except Exception as exc:
            result = None
            error = type(exc).__name__
            if isinstance(exc, (LocalQuotaDeadline, ProviderThrottleDeadline)):
                retry_delay = max(retry_delay, exc.retry_after)
            status = "failed" if row["attempts"] + 1 >= MAX_ATTEMPTS else "queued"
            if status == "failed":
                escalation = "judge_unavailable"
            LOG.warning("evaluation attempt failed job=%s type=%s", row["id"], error)
        with self.store.tx() as conn:
            now = time.time()
            conn.execute("""
                UPDATE eval_jobs_v1 SET status=?, available=?, finished=?, result=?, error=?, escalation=?
                WHERE id=? AND status='running'
            """, (status, now + retry_delay, None if status == "queued" else now,
                  json.dumps(result) if result else None, error, escalation, row["id"]))
        return True

    async def loop(self):
        while True:
            try:
                await asyncio.to_thread(self.discover)
                worked = await self.process_one()
            except Exception as exc:
                LOG.error("evaluation worker error type=%s", type(exc).__name__)
                worked = False
            if not worked:
                await asyncio.sleep(2)

    def review(self, principal, job_id, grade, dataset_candidate):
        if principal.role != Role.EVALUATOR:
            raise Denied("review access denied")
        with self.store.tx() as conn:
            job = conn.execute("SELECT * FROM eval_jobs_v1 WHERE id=? AND tenant=?",
                               (job_id, principal.tenant)).fetchone()
            if job is None or not job["snapshot"] or job["status"] not in ("done", "failed"):
                raise Denied("review unavailable")
            result = validate_grade(grade, json.loads(job["snapshot"]))
            cursor = conn.execute("""
                INSERT INTO eval_reviews_v1 VALUES(?,?,?,?,?,?)
                ON CONFLICT(job_id,actor) DO NOTHING
            """, (uuid.uuid4().hex, job_id, principal.subject, json.dumps(result), int(dataset_candidate), time.time()))
            return cursor.rowcount == 1

    def dashboard(self, principal):
        with self.store.tx() as conn:
            jobs = [dict(row) for row in conn.execute("""
                SELECT id,incident_id,fixture,model,rubric,status,attempts,created,finished,result,error,escalation,
                       (SELECT payload FROM eval_trace_observations_v1 WHERE job_id=eval_jobs_v1.id) AS observation
                FROM eval_jobs_v1 WHERE tenant=? AND status!='skipped'
                ORDER BY (escalation IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM eval_reviews_v1 h WHERE h.job_id=eval_jobs_v1.id)) DESC, created DESC LIMIT 50
            """, (principal.tenant,))]
            for job in jobs:
                job["result"] = json.loads(job["result"]) if job["result"] else None
                job["observation"] = json.loads(job["observation"]) if job["observation"] else None
                job["reviews"] = [dict(row) for row in conn.execute("""
                    SELECT actor,grade,dataset_candidate,created FROM eval_reviews_v1
                    WHERE job_id=? ORDER BY created
                """, (job["id"],))]
                for review in job["reviews"]:
                    review["grade"] = json.loads(review["grade"])
                if principal.role == Role.EVALUATOR and not any(
                    review["actor"] == principal.subject for review in job["reviews"]
                ):
                    job["result"] = None
                    job["reviews"] = []
            counts = dict(conn.execute("SELECT status,count(*) FROM eval_jobs_v1 WHERE tenant=? GROUP BY status",
                                       (principal.tenant,)))
            suites = [dict(row) for row in conn.execute("""
                SELECT id,status,created,report FROM eval_suites_v1 WHERE tenant=? ORDER BY created DESC LIMIT 10
            """, (principal.tenant,))]
            recent = [json.loads(row[0])["grade"] for row in conn.execute("""
                SELECT result FROM eval_jobs_v1 WHERE tenant=? AND rubric=? AND model=? AND status='done'
                ORDER BY finished DESC LIMIT 40
            """, (principal.tenant, RUBRIC, self.model))]
            pairs = [(json.loads(row[0]), json.loads(row[1])["grade"]) for row in conn.execute("""
                SELECT h.grade,j.result FROM eval_reviews_v1 h JOIN eval_jobs_v1 j ON h.job_id=j.id
                WHERE j.tenant=? AND j.rubric=? AND j.model=? AND j.status='done'
                ORDER BY h.created DESC LIMIT 200
            """, (principal.tenant, RUBRIC, self.model))]
        for suite in suites:
            suite["report"] = json.loads(suite["report"])
        return {"jobs": jobs, "counts": counts, "suites": suites, "model": self.model, "rubric": RUBRIC,
                "sample_rate": self.sample_rate, "agreement": agreement(pairs, DIMENSIONS),
                "quality": quality_window(recent, DIMENSIONS)}

    def snapshot(self, principal, job_id):
        if principal.role != Role.EVALUATOR:
            raise Denied("review access denied")
        with self.store.tx() as conn:
            row = conn.execute("SELECT snapshot FROM eval_jobs_v1 WHERE tenant=? AND id=?",
                               (principal.tenant, job_id)).fetchone()
        if not row or not row[0]:
            raise Denied("review unavailable")
        return json.loads(row[0])

    def trials(self, principal, suite_id, offset):
        with self.store.tx() as conn:
            suite = conn.execute("SELECT 1 FROM eval_suites_v1 WHERE id=? AND tenant=?",
                                 (suite_id, principal.tenant)).fetchone()
            if not suite:
                raise Denied("suite unavailable")
            rows = conn.execute("""
                SELECT case_id,mode,trial,result FROM eval_trials_v1 WHERE suite_id=?
                ORDER BY case_id,mode,trial LIMIT 100 OFFSET ?
            """, (suite_id, offset))
            return [{**dict(row), "result": json.loads(row["result"])} for row in rows]

    def dataset_candidates(self, principal, offset):
        if principal.role != Role.EVALUATOR:
            raise Denied("candidate access denied")
        with self.store.tx() as conn:
            rows = conn.execute("""
                SELECT j.id AS job_id,j.fixture,j.rubric,h.actor,h.grade,h.created
                FROM eval_reviews_v1 h JOIN eval_jobs_v1 j ON j.id=h.job_id
                WHERE j.tenant=? AND h.dataset_candidate=1
                ORDER BY h.created DESC,h.id LIMIT 100 OFFSET ?
            """, (principal.tenant, offset))
            return [{**dict(row), "grade": json.loads(row["grade"])} for row in rows]
