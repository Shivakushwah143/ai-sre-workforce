import json, os
from pathlib import Path
from .policy import sanitize_evidence, suspicious_evidence, Denied
PATH = Path(os.getenv('SRE_DATASET', Path(__file__).resolve().parents[2]/'datasets/incidents.json'))
def cases():
    return {r['id']: r for r in json.loads(PATH.read_text())}
def safe_records(case_id, category):
    if category not in ('logs','metrics','deployments') or case_id not in cases(): raise Denied('unknown fixture or category')
    records=[]
    for raw in cases()[case_id][category]:
        safe=sanitize_evidence(raw)
        # Quarantine suspicious text rather than forwarding instructions to a model.
        records.append({'id':safe.split()[0], 'source':category, 'text':'[QUARANTINED]' if suspicious_evidence(safe) else safe, 'quarantined':suspicious_evidence(safe)})
    return records
