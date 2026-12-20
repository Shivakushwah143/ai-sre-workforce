"""Actual Compose/API/Groq smoke and matched benchmark. Does not fabricate samples."""
import json,os,time,urllib.request,urllib.error
from pathlib import Path
root=Path(__file__).resolve().parents[1]
if (root/'.env').exists():
    for line in (root/'.env').read_text().splitlines():
        if '=' in line and not line.startswith('#'):
            k,v=line.split('=',1);os.environ.setdefault(k,v.strip())
base=os.getenv('SRE_URL','http://localhost:8080'); E=os.environ['SRE_ENGINEER_TOKEN'];A=os.environ['SRE_APPROVER_TOKEN']
def call(path,token=E,body=None):
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=20) as response: return json.load(response)
def await_state(i,states):
    deadline=time.monotonic()+300
    while time.monotonic()<deadline:
        d=call('/api/incidents/'+i)
        if d['run']['job']=='failed': raise RuntimeError('Workflow failed: '+str(d['run']['error']))
        if d['run']['job'] in states: return d
        time.sleep(1)
    raise TimeoutError('workflow polling timed out')
if __name__=='__main__':
    report={'status':'running','samples':[]}; path=Path(os.getenv('SRE_LIVE_REPORT',str(root/'reports/live-smoke.json')));path.parent.mkdir(parents=True,exist_ok=True)
    try:
        assert call('/health')['groq_configured'];assert call('/api/me')['role']=='investigator';assert call('/api/me',A)['role']=='approver'
        with urllib.request.urlopen(base,timeout=10) as r: assert b'AI SRE Workforce' in r.read()
        for fixture in call('/api/fixtures'):
            for mode in ('baseline','improved'):
                t=time.monotonic();i=call('/api/incidents',body={'fixture':fixture['id'],'query':fixture['query'],'mode':mode})['id']; d=await_state(i,{'waiting','done'})
                investigation_ms=(time.monotonic()-t)*1000
                if d['run']['job']=='waiting':
                    call('/api/incidents/'+i+'/decision',A,{'digest':d['proposal_digest'],'approve':True});d=await_state(i,{'done'})
                spans=[s for tr in d['traces'] for s in tr['spans']]; names={s['name'] for s in spans}
                if d['run']['stage']=='resolved': assert sum(a['event']=='simulated_remediation' for a in d['audit'])==1
                assert 'example-fixture-secret' not in json.dumps(d)
                assert {'groq.inference','workflow.collect_evidence','mcp.call','deepagents.investigation'}<=names
                sample={'id':i,'fixture':fixture['id'],'mode':mode,'outcome':d['run']['stage'],'evaluation':d['evaluation'],'investigation_client_ms':investigation_ms,'collection_ms':next(s['duration_ms'] for s in spans if s['name']=='workflow.collect_evidence'),'delegation_observed':'agent.tool.task' in names,'traces':d['traces']}
                report['samples'].append(sample);path.write_text(json.dumps(report,indent=2))
        # Keep quality failures distinct from transport success.
        report['status']='passed' if all(s['outcome']=='resolved' and s['evaluation']['action_correct'] and s['evaluation']['evidence_recall']>=.66 and s['delegation_observed'] for s in report['samples']) else 'quality_gate_failed'
    except Exception as e:
        report['status']='failed';report['error_type']=type(e).__name__;raise
    finally:path.write_text(json.dumps(report,indent=2))
    if report['status']!='passed':raise SystemExit('Quality gate failed')
