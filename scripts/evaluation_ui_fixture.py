"""Serve the real UI and evaluation API with generated, synthetic review data."""
import asyncio
import socket
import sys
import tempfile
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sre.api import create_app
from sre.evaluation import Evaluation
from sre.fixtures import cases, safe_records
from sre.judge import RUBRIC
from sre.policy import Principal, Role
from sre.workflow import execute

ENGINEER = Principal("ui-engineer", "lab", Role.INVESTIGATOR)
EXPERT = Principal("ui-expert", "lab", Role.EVALUATOR)


async def seed(app):
    store = app.state.store
    case = cases()["deploy-regression"]
    incident = store.submit(ENGINEER, case, case["query"], "improved")
    store.claim()

    async def reader(principal, fixture, category, trace):
        return safe_records(fixture, category)

    async def investigator(*args, **kwargs):
        return {"cause": "Missing payment-region configuration after rollout.",
                "explanation": "Release timing matches the errors.", "evidence_ids": ["L1", "M1", "D1"],
                "confidence": .9, "action": "rollback_simulated_deploy"}

    async def judge(snapshot, model):
        return {"model": model, "rubric": RUBRIC,
                "grade": {"correctness": 2, "faithfulness": 1, "remediation": 2,
                          "evidence_ids": ["L1", "D1"], "rationale": "Partially supported by the logs."}}

    await execute(store, incident, reader=reader, investigator=investigator)
    evaluation = Evaluation(store)
    evaluation.discover()
    assert await evaluation.process_one(judge)


def main():
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        app = create_app(Path(tmp) / "browser.sqlite", worker=False, identities=[
            ("e" * 32, ENGINEER), ("r" * 32, EXPERT),
        ])
        asyncio.run(seed(app))
        app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        print(f"SRE_EVAL_URL=http://127.0.0.1:{listener.getsockname()[1]}", flush=True)
        uvicorn.Server(uvicorn.Config(app, log_level="error")).run(sockets=[listener])


if __name__ == "__main__":
    main()
