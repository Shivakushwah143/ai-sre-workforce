"""The outer LangGraph owns incident state and all effects; Deep Agents are a bounded node."""
import asyncio,json
from pathlib import Path
from typing import TypedDict
from .policy import Principal,Role,Denied
from .fixtures import cases
from .tracing import Trace
from .mcp_client import read_evidence
from .analysis import evaluate
from .agents import investigate
from .evaluation import wire_snapshot

class State(TypedDict,total=False):
    incident_id:str
    evidence:list[dict]
    report:dict
    route:str
    digest:str
    approved:bool
    receipt:dict
    outcome:str
    compact_evidence:list[dict]

def make_graph(store,i,trace,checkpointer,*,reader=None,investigator=None):
    from langgraph.graph import StateGraph,START,END
    from langgraph.types import interrupt
    r=store.get_run(i); p=Principal(r['requester'],r['tenant'],Role.INVESTIGATOR)
    reader = reader or read_evidence
    investigator = investigator or investigate
    async def detect(s):
        with trace.span('workflow.detect'):
            store.update(i,stage='detect'); return {'incident_id':i}
    async def gather(s):
        with trace.span('workflow.collect_evidence'):
            store.update(i,stage='collect_evidence')
            categories=('logs','metrics','deployments')
            if r['mode']=='improved':
                groups=await asyncio.gather(*(reader(p,r['fixture'],c,trace) for c in categories),return_exceptions=True)
                for group in groups:
                    if isinstance(group,BaseException): raise group
            else: groups=[await reader(p,r['fixture'],c,trace) for c in categories]
            evidence=[x for group in groups for x in group]; trace.metric('quarantined_records',sum(x['quarantined'] for x in evidence)); return {'evidence':evidence}
    async def compact(s):
        with trace.span('workflow.compact_evidence'):
            from .agents import compact_evidence
            compacted=compact_evidence(s['evidence'],max_records=36,max_chars=700)
            trace.metric('evidence_records_before_compaction',len(s['evidence']))
            trace.metric('evidence_records_after_compaction',len(compacted))
            return {'compact_evidence':compacted}
    async def route(s):
        with trace.span('workflow.route_analysis'):
            from .agents import route_incident
            selected=route_incident(r['query'],s.get('compact_evidence',s['evidence']))
            trace.metric('analysis_route_complex',int(selected=='complex'))
            return {'route':selected}
    async def analyze(s):
        with trace.span('workflow.analyze'):
            store.update(i,stage='investigate')
            try:
                report=await investigator(r['query'],s.get('compact_evidence',s['evidence']),trace,route=s.get('route'),original_evidence=s['evidence'])
            except (Denied,TimeoutError) as exc:
                trace.metric('analysis_fallback.'+type(exc).__name__,1)
                report={'cause':'Analysis budget exhausted','explanation':'The investigation could not complete within its bounded model and time budget; escalating safely.','evidence_ids':[],'action':'escalate','confidence':0.0}
            case = cases()[r['fixture']]
            store.update(i,report=json.dumps(report))
            store.save_eval(i,evaluate(case,report),wire_snapshot(case,report,s['evidence']))
            return {'report':report}
    async def propose(s):
        with trace.span('governance.propose'):
            proposal=store.propose_once(p,i,s['report']['action']); store.update(i,stage='approval'); return {'digest':proposal.digest()}
    async def approval(s):
        # No side effects before interrupt; caller checks persisted approval and exact digest.
        decision=interrupt({'incident_id':i,'digest':s['digest'],'action':s['report']['action']})
        with trace.span('governance.approval_gate'):
            row=store.inspect(p,i)
            if decision is True and row['status'] in ('approved','remediated') and row['approval_digest']==s['digest']: return {'approved':True}
            if decision is False and row['status']=='rejected': return {'approved':False}
            raise Denied('invalid resume decision')
    async def remediate(s):
        with trace.span('workflow.simulated_remediation'):
            store.update(i,stage='remediate'); row=store.inspect(p,i)
            from .policy import Proposal
            proposal=Proposal(i,row['tenant'],row['action'],row['service'],row['revision'])
            if proposal.digest()!=s['digest']: raise Denied('proposal mismatch')
            return {'receipt':store.remediate(p,proposal)}
    async def verify(s):
        with trace.span('workflow.verify'):
            store.update(i,stage='verify'); row=store.inspect(p,i)
            return {'outcome':'resolved' if row['simulated_healthy'] and s['receipt']['healthy'] else 'escalated'}
    async def escalate(s):
        with trace.span('workflow.escalate'): return {'outcome':'rejected' if s.get('approved') is False else 'escalated'}
    g=StateGraph(State)
    for name,fn in [('detect',detect),('gather',gather),('compact',compact),('route',route),('analyze',analyze),('propose',propose),('approval',approval),('remediate',remediate),('verify',verify),('escalate',escalate)]: g.add_node(name,fn)
    g.add_edge(START,'detect'); g.add_edge('detect','gather'); g.add_edge('gather','compact'); g.add_edge('compact','route'); g.add_edge('route','analyze')
    g.add_conditional_edges('analyze',lambda s:'escalate' if s['report']['action']=='escalate' else 'propose',{'escalate':'escalate','propose':'propose'})
    g.add_edge('propose','approval'); g.add_conditional_edges('approval',lambda s:'remediate' if s['approved'] else 'escalate',{'remediate':'remediate','escalate':'escalate'})
    g.add_edge('remediate','verify'); g.add_edge('verify',END); g.add_edge('escalate',END)
    return g.compile(checkpointer=checkpointer)

async def execute(store,i,*,reader=None,investigator=None):
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.types import Command
    trace=Trace(sink=lambda data:store.save_trace(i,data))
    cfg={'configurable':{'thread_id':i},'recursion_limit':24}
    try:
        with trace.span('workflow.run'):
            async with AsyncSqliteSaver.from_conn_string(str(Path(store.path).with_name('graph.sqlite'))) as saver:
                graph=make_graph(store,i,trace,saver,reader=reader,investigator=investigator); snapshot=await graph.aget_state(cfg); row=store.get_run(i)
                if not snapshot.values: inp={'incident_id':i}
                elif any(t.interrupts for t in snapshot.tasks):
                    if row['status'] not in ('approved','rejected','remediated'):
                        store.update(i,job='waiting',stage='approval'); return
                    inp=Command(resume=row['status'] in ('approved','remediated'))
                elif snapshot.next: inp=None
                else:
                    store.update(i,job='done',stage=snapshot.values.get('outcome','escalated')); return
                result=await graph.ainvoke(inp,cfg)
                if result.get('__interrupt__'):
                    # Only allow human decision after graph has durably persisted the interrupt.
                    store.update(i,job='waiting',stage='approval',error=None)
                else: store.update(i,job='done',stage=result.get('outcome','escalated'),error=None)
    except Exception as exc:
        # No provider body / raw secrets persisted. Failed jobs are explicitly resumable.
        store.update(i,job='failed',error=type(exc).__name__)
        raise
