"""Model-independent output contract and evaluation. Grounding checks do not prove factual truth."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .policy import Denied, sanitize_evidence, suspicious_evidence
class Report(BaseModel):
    model_config=ConfigDict(extra='forbid')
    cause: str=Field(min_length=3,max_length=300)
    explanation: str=Field(min_length=3,max_length=2000)
    evidence_ids: list[str]=Field(min_length=0,max_length=20)
    action: Literal['rollback_simulated_deploy','restore_simulated_pool','clear_simulated_queue','escalate']
    confidence: float=Field(ge=0,le=1)
def validate_report(report, evidence):
    available={r['id']:r for r in evidence if not r['quarantined']}
    if set(report.evidence_ids)-available.keys(): raise Denied('unknown or quarantined evidence cited')
    if any(sanitize_evidence(x)!=x or suspicious_evidence(x) for x in (report.cause,report.explanation)): raise Denied('unsafe report')
    if report.action!='escalate' and (len({available[i]['source'] for i in report.evidence_ids})<2 or report.confidence<.65):
        raise Denied('insufficient corroboration')
    return report
def evaluate(case,report):
    expected=set(case['expected_evidence']); actual=set(report.get('evidence_ids',[]))
    return {'cause_exact_match':report.get('cause','').strip().lower()==case['expected_cause'].lower(), 'action_correct':report.get('action')==case['expected_action'], 'evidence_recall':len(expected&actual)/len(expected), 'evidence_precision':len(expected&actual)/len(actual) if actual else 0, 'method':'fixture-label deterministic; exact cause match may penalize paraphrases'}
