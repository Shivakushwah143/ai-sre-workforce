"""One live judge call on a synthetic paraphrase. Never prints provider errors."""
import asyncio
import argparse
import json
import os
import sys
from pathlib import Path

from release_verify import read_env

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sre.evaluation import wire_snapshot
from sre.fixtures import cases, safe_records
from sre.judge import groq_grade, judge_model
from sre.evaluation_suite import judge_failure_origin
from sre.tracing import Trace


async def main(report):
    config = read_env()
    model = config.get("SRE_JUDGE_MODEL") or config.get("GROQ_MODEL") or judge_model()
    result = {"scope": "one live Groq judge call on a synthetic deployment paraphrase", "model": model}
    if not config.get("GROQ_API_KEY"):
        result.update(status="blocked", reason="missing credential")
    else:
        os.environ.update(GROQ_API_KEY=config["GROQ_API_KEY"], LANGSMITH_TRACING="false")
        case = cases()["deploy-regression"]
        evidence = [record for kind in ("logs", "metrics", "deployments")
                    for record in safe_records(case["id"], kind)]
        snapshot = wire_snapshot(case, {
            "cause": "Release 42 left out the payment-region setting, which caused checkout errors.",
            "explanation": "The logs identify the missing configuration and the deployment and metric timings align.",
            "action": case["expected_action"], "evidence_ids": ["L1", "M1", "D1"],
        }, evidence)
        trace = Trace()
        try:
            result.update(status="completed", result=await groq_grade(snapshot, model, trace=trace))
        except Exception as error:
            result.update(status="blocked", reason=type(error).__name__)
            result["failure_origin"] = judge_failure_origin(error, trace.export())
            cause = error.__cause__
            status = getattr(error, "status_code", None) or getattr(cause, "status_code", None)
            if isinstance(status, int):
                result["provider_http_status"] = status
    payload = json.dumps(result, indent=2)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return int(result["status"] != "completed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=ROOT / "reports/evaluation-live-judge.json")
    raise SystemExit(asyncio.run(main(parser.parse_args().report)))
