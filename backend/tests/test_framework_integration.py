"""Actual framework smoke tests; missing framework dependencies are reported as skips."""
import asyncio,os
import pytest
from sre.policy import Principal,Role
from sre.tracing import Trace
from sre.runtime import Runtime
from sre.fixtures import cases

def test_real_mcp(monkeypatch,tmp_path):
    pytest.importorskip('mcp')
    from sre.mcp_client import read_evidence
    monkeypatch.chdir(tmp_path)
    result=asyncio.run(read_evidence(Principal('e','t',Role.INVESTIGATOR),'injection-regression','logs',Trace()))
    assert result[1]['quarantined'] and result[1]['text']=='[QUARANTINED]'

def test_real_graph_approval_interrupt_reopen(tmp_path,monkeypatch):
    pytest.importorskip('langgraph');pytest.importorskip('langgraph.checkpoint.sqlite.aio')
    # Only model and MCP boundaries are stubbed in this isolated graph integration test.
    from sre import workflow
    async def reads(p,fixture,category,trace): return []
    async def model(*args,route=None,original_evidence=None): return {'cause':'deployment regression','explanation':'test double','action':'rollback_simulated_deploy','evidence_ids':['L1','M1','D1'],'confidence':.9}
    monkeypatch.setattr(workflow,'read_evidence',reads);monkeypatch.setattr(workflow,'investigate',model)
    store=Runtime(tmp_path/'test.sqlite');e=Principal('e','t',Role.INVESTIGATOR);a=Principal('a','t',Role.APPROVER)
    i=store.submit(e,cases()['deploy-regression'],'investigate','improved');store.claim();asyncio.run(workflow.execute(store,i))
    assert store.get_run(i)['job']=='waiting';row=store.inspect(e,i)
    from sre.policy import Proposal
    digest=Proposal(i,row['tenant'],row['action'],row['service'],row['revision']).digest()
    store.decide_bound(a,i,digest,True);store=Runtime(store.path);store.claim();asyncio.run(workflow.execute(store,i));assert store.get_run(i)['stage']=='resolved'

def test_live_groq_deep_agents():
    if not os.getenv('GROQ_API_KEY'): pytest.skip('No GROQ_API_KEY')
    pytest.importorskip('deepagents');pytest.importorskip('langchain_groq')
    from sre.agents import investigate
    from sre.fixtures import safe_records
    evidence=sum([safe_records('deploy-regression',c) for c in ('logs','metrics','deployments')],[])
    trace=Trace()
    report=asyncio.run(investigate('Investigate checkout errors.',evidence,trace,route='complex'))
    exported=trace.export()
    calls=sum(s['name']=='groq.inference' for s in exported['spans'])
    completed=sum(m['value'] for m in exported['metrics'] if m['name']=='agent.delegation_completed')
    assert report['action']=='rollback_simulated_deploy', report
    assert report['evidence_ids']
    assert 1<=calls<=5
    assert completed==1, 'Successful specialist delegation was not observed'
    assert any(s['name']=='agent.tool.task' and s['status']=='ok' for s in exported['spans'])
    print(f'Live complex: {calls} provider attempts, {completed} completed delegation, {exported["elapsed_ms"]/1000:.2f}s traced')
