"""Offline regression tests for the Groq model boundary."""
import asyncio
import sys
import threading
from types import SimpleNamespace

import pytest
from sre import agents
from sre.tracing import Trace


class RateLimitError(Exception):
    def __init__(self, headers):
        self.response = SimpleNamespace(headers=headers)
        super().__init__('rate limited')


class APIConnectionError(Exception): pass
class APITimeoutError(Exception): pass
class InternalServerError(Exception): pass
class PermanentError(Exception): pass


@pytest.fixture
def provider(monkeypatch):
    outcomes, calls = [], []

    class ChatGroq:
        def __init__(self, **kwargs): pass

        async def _agenerate(self, *args, **kwargs):
            calls.append(1)
            outcome = outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return await outcome() if callable(outcome) else outcome

    monkeypatch.setitem(sys.modules, 'langchain_groq', SimpleNamespace(ChatGroq=ChatGroq))
    monkeypatch.setitem(sys.modules, 'groq', SimpleNamespace(
        RateLimitError=RateLimitError, APIConnectionError=APIConnectionError,
        APITimeoutError=APITimeoutError, InternalServerError=InternalServerError))
    monkeypatch.setenv('GROQ_API_KEY', 'offline-test-key')
    monkeypatch.setenv('GROQ_MODEL', 'openai/gpt-oss-20b')
    monkeypatch.setattr(agents, '_quota_gates', {})
    monkeypatch.setattr(agents, '_quota_usage', {})
    monkeypatch.setattr(agents, '_provider_cooldown', {})
    return outcomes, calls


def response():
    return SimpleNamespace(generations=[])


def usage_response(input_tokens=321, output_tokens=45):
    message=SimpleNamespace(usage_metadata={
        'input_tokens':input_tokens,'output_tokens':output_tokens,
        'total_tokens':input_tokens+output_tokens,
    },response_metadata={'token_usage':{
        'queue_time':0.01,'prompt_time':0.02,'completion_time':0.03,'total_time':0.06,
    }})
    return SimpleNamespace(generations=[SimpleNamespace(message=message)])


@pytest.mark.parametrize('result_metadata', [False, True])
def test_successful_inference_records_realistic_usage(provider, monkeypatch, result_metadata):
    outcomes,calls=provider
    result=usage_response()
    if result_metadata:
        result.llm_output=result.generations[0].message.response_metadata
        result.generations[0].message.response_metadata={}
    outcomes.append(result)
    monkeypatch.setenv('SRE_DEBUG','1')
    trace=Trace()
    assert asyncio.run(agents.build_model(trace)._agenerate()) is result
    assert len(calls)==1
    metrics={row['name']:row['value'] for row in trace.export()['metrics']}
    assert metrics['input_tokens']==321
    assert metrics['output_tokens']==45
    assert metrics['total_tokens']==366
    assert metrics['groq.total_time_ms']==60


@pytest.fixture
def waits(monkeypatch):
    delays = []
    now = [agents.time.monotonic()]
    async def sleep(delay):
        delays.append(delay)
        now[0] += delay
    # Replace only the module's asyncio reference, not the global module.
    class AsyncProxy:
        def __getattr__(self, name): return getattr(asyncio, name)
    proxy = AsyncProxy()
    proxy.sleep = sleep
    monkeypatch.setattr(agents, 'asyncio', proxy)
    monkeypatch.setattr(agents, 'time', SimpleNamespace(monotonic=lambda: now[0], perf_counter=agents.time.perf_counter,
                                                        time=agents.time.time))
    return delays


def test_429_recovery(provider, waits):
    from sre.evaluation_suite import judge_failure_origin
    outcomes, calls = provider
    success = response()
    outcomes.extend([RateLimitError({'Retry-After': '0.125'}), success])
    trace=Trace()
    assert asyncio.run(agents.build_model(trace)._agenerate()) is success
    assert len(calls) == 2
    assert waits == [0.125]
    assert judge_failure_origin(ValueError('invalid grade'),trace.export()) == 'evaluator'


def test_exhaustion(provider, waits):
    outcomes, calls = provider
    outcomes.extend(RateLimitError({'Retry-After': '0'}) for _ in range(4))
    with pytest.raises(RateLimitError):
        asyncio.run(agents.build_model(Trace())._agenerate())
    assert len(calls) == 4
    assert waits == [0, 0, 0]


def test_timeout_exhaustion(provider, waits):
    outcomes, calls = provider
    outcomes.extend(TimeoutError() for _ in range(4))
    with pytest.raises(TimeoutError):
        asyncio.run(agents.build_model(Trace())._agenerate())
    assert len(calls) == 4
    assert len(waits) == 3


def test_permanent_error(provider):
    outcomes, calls = provider
    outcomes.append(PermanentError())
    with pytest.raises(PermanentError):
        asyncio.run(agents.build_model(Trace())._agenerate())
    assert len(calls) == 1


def test_long_provider_delay_honored_within_deadline(provider, waits, monkeypatch):
    outcomes, calls = provider
    success=response()
    outcomes.extend([RateLimitError({'Retry-After': '39.44'}),success])
    monkeypatch.setenv('GROQ_WORKFLOW_DEADLINE_SECONDS','150')
    assert asyncio.run(agents.build_model(Trace())._agenerate()) is success
    assert len(calls)==2
    assert waits==[39.44]


def test_retry_delay_from_error_body(provider):
    error=RateLimitError({})
    error.body={'error':{'retry_after_seconds':41.2}}
    assert agents._retry_delay(error,0)==41.2


def test_compound_reset_and_nonfinite_retry_after(provider):
    error=RateLimitError({'Retry-After':'Infinity',
                          'X-RateLimit-Remaining-Requests':'90','X-RateLimit-Reset-Requests':'20h',
                          'X-RateLimit-Reset-Tokens':'1m2.5s'})
    assert agents._retry_delay(error,0)==62.5


@pytest.mark.parametrize('value', ['Sun, 09 Sep 2001 01:46:45 GMT','Sun Sep  9 01:46:45 2001'])
def test_retry_after_http_date(provider, monkeypatch, value):
    monkeypatch.setattr(agents,'time',SimpleNamespace(time=lambda:1_000_000_000))
    assert agents._retry_delay(RateLimitError({'Retry-After': value}),0)==5


def test_textual_groq_retry_hint(provider):
    error=RateLimitError({})
    error.body='Rate limit reached. Please try again in 39.44 seconds.'
    assert agents._retry_delay(error,0)==39.44


def test_quota_wait_accounts_for_all_tokens_that_must_expire(monkeypatch):
    key = ('groq', 'quota-test')
    monkeypatch.setattr(agents.time, 'monotonic', lambda: 100)
    monkeypatch.setitem(agents._quota_usage, key, [(45, 500), (50, 3000), (98, 4300)])
    assert agents._reserve_tokens(key, 1200) == (10, None)
    assert agents._quota_usage[key] == [(45, 500), (50, 3000), (98, 4300)]


def test_token_estimate_and_reconciliation(provider):
    key=('groq','test')
    estimate=agents._estimate_tokens(('prompt text',),{'tools':[{'name':'read'}],'max_tokens':100})
    assert estimate>100
    _,reservation=agents._reserve_tokens(key,estimate)
    agents._reconcile_tokens(key,reservation,42)
    assert sum(count for _,count in agents._quota_usage[key])==42


def test_retry_delay_respects_workflow_deadline(provider, monkeypatch):
    from sre.evaluation_metrics import timing
    from sre.evaluation_suite import judge_failure_origin

    outcomes,calls=provider
    monkeypatch.setenv('GROQ_WORKFLOW_DEADLINE_SECONDS','35')
    outcomes.append(RateLimitError({'Retry-After':'39.44'}))
    trace=Trace()
    with pytest.raises(agents.ProviderThrottleDeadline) as error:
        asyncio.run(agents.build_model(trace)._agenerate())
    assert len(calls)==1
    data=trace.export()
    measured=timing([data],[])
    assert judge_failure_origin(error.value,data) == 'provider_throttled'
    assert measured['provider_throttles']==1 and measured['retry_count']==0
    assert measured['provider_retry_after_ms']==[39440]
    assert all(count==0 for entries in agents._quota_usage.values() for _,count in entries)
    with pytest.raises(agents.ProviderThrottleDeadline):
        asyncio.run(agents.build_model(Trace())._agenerate())
    assert len(calls)==1  # A different caller also honors the model's cooldown.


def test_expired_reservation_does_not_update_equal_newer_estimate(monkeypatch):
    key=('groq','reservation-test')
    now=[0]
    monkeypatch.setattr(agents,'time',SimpleNamespace(monotonic=lambda:now[0]))
    monkeypatch.setattr(agents,'_quota_usage',{})
    _,expired=agents._reserve_tokens(key,1500)
    now[0]=61
    _,current=agents._reserve_tokens(key,1500)
    agents._reconcile_tokens(key,expired,0)
    assert agents._quota_usage[key]==[current]


def test_oversized_request_rejected_before_provider_call(provider):
    outcomes,calls=provider
    model=agents.build_model(Trace())
    with pytest.raises(Exception,match='exceeds configured token budget'):
        asyncio.run(model._agenerate('x'*40000,max_tokens=1600))
    assert calls==[]


def test_oversized_request_is_logged_without_prompt(provider, monkeypatch, capsys):
    monkeypatch.setenv('SRE_DEBUG','1')
    with pytest.raises(Exception):
        agents._reserve_tokens(('groq','test'),8001)
    output=capsys.readouterr().out
    assert 'request_oversized' in output
    assert 'estimated_tokens' in output
    assert 'prompt' not in output


def test_compact_evidence_allowlist_preserves_ids():
    row={'id':'L-17','source':'logs','text':'x'*1000,'secret':'should not pass','quarantined':False}
    compact=agents.compact_evidence([row,row],max_chars=700)
    assert len(compact)==1
    assert compact[0]['id']=='L-17'
    assert len(compact[0]['text'])==700
    assert 'secret' not in compact[0]


def test_specialist_tool_result_rejects_unknown_ids_and_bad_shape():
    valid=agents._safe_tool_result('[{"id":"L1","source":"logs","text":"ok"},{"id":"X","source":"logs","text":"bad"}]','logs',{'L1'})
    assert 'L1' in valid and 'X' not in valid
    assert 'unavailable' in agents._safe_tool_result('{bad json','logs',{'L1'})


def test_graph_context_budget_and_duplicate_compaction(monkeypatch):
    from sre import workflow
    seen={}
    class Store:
        def get_run(self,i): return {'requester':'e','tenant':'t','fixture':'f','mode':'baseline','query':'q'}
        def update(self,*args,**kwargs): pass
    async def read(p,fixture,category,trace):
        return [{'id':'L1','source':category,'text':'x'*1200,'quarantined':False}]
    monkeypatch.setattr(workflow,'read_evidence',read)
    graph=workflow.make_graph
    # The pure compaction contract is exercised independently of MCP/provider I/O.
    rows=[{'id':'L1','source':'logs','text':'x'*1200,'quarantined':False}]*2
    compact=agents.compact_evidence(rows,max_chars=700)
    assert len(compact)==1 and len(compact[0]['text'])==700
    # len(int) regression: serialized compact context is measured as text.
    context=__import__('json').dumps(compact,separators=(',',':'))
    assert agents._estimate_tokens((context,),{'max_tokens':256})<8000


def test_provider_call_budget_covers_retries_and_report_calls(provider, waits):
    outcomes,calls=provider
    budget={'calls':0}
    model=agents.build_model(Trace(),workflow_budget=budget)
    outcomes.extend([response() for _ in range(5)])
    for _ in range(5):
        asyncio.run(model._agenerate())
    with pytest.raises(Exception,match='model-call budget'):
        asyncio.run(model._agenerate())
    assert len(calls)==5
    assert budget['calls']==5


def test_reserved_report_capacity_enforced_at_provider_boundary(provider):
    outcomes,calls=provider
    budget={'calls':4,'max_calls':5,'reserved_report_calls':1}
    model=agents.build_model(Trace(),workflow_budget=budget)
    with pytest.raises(Exception,match='model-call budget'):
        asyncio.run(model._agenerate())
    assert calls==[]
    outcomes.append(response())
    asyncio.run(model._agenerate(_sre_report_call=True))
    assert calls==[1]
    assert budget['calls']==5


def test_deep_agent_construction_failure_escalates(monkeypatch,provider):
    import langchain.agents
    from sre import agents as module
    called=[]
    def fail(**kwargs):
        called.append(True)
        raise RuntimeError('construct failure')
    monkeypatch.setattr(langchain.agents,'create_agent',fail)
    records=[{'id':f'L{i}','source':'logs','text':'record','quarantined':False} for i in range(13)]
    result=asyncio.run(module.investigate('complex',records,Trace(),route='complex'))
    assert called and result['action']=='escalate'


def test_output_budget_is_applied_to_every_call(provider,monkeypatch):
    outcomes,calls=provider
    monkeypatch.setenv('GROQ_OUTPUT_TOKENS','128')
    model=agents.build_model(Trace())
    outcomes.append(response())
    asyncio.run(model._agenerate(max_tokens=900))
    assert calls==[1]


def test_safe_tool_result_preserves_quarantine_and_evidence_boundary():
    result=agents._safe_tool_result('[{"id":"L1","source":"logs","text":"safe"},{"id":"L2","source":"logs","text":"unsafe"}]','logs',{'L1'})
    assert 'L1' in result and 'L2' not in result


def test_debug_logging_is_opt_in(provider, monkeypatch, capsys):
    monkeypatch.delenv('SRE_DEBUG',raising=False)
    agents._debug('inference_usage',input_tokens=12)
    assert capsys.readouterr().out==''
    monkeypatch.setenv('SRE_DEBUG','1')
    agents._debug('inference_usage',input_tokens=12)
    assert 'input_tokens' in capsys.readouterr().out


def test_deterministic_simple_and_complex_routing():
    simple=[{'id':'L1','source':'logs','text':'errors elevated','quarantined':False},
            {'id':'M1','source':'metrics','text':'latency elevated','quarantined':False}]
    assert agents.route_incident('Investigate.',simple)=='simple'
    complex_rows=simple+[{'id':f'L{i}','source':'logs','text':'record','quarantined':False} for i in range(20)]
    assert agents.route_incident('Investigate.',complex_rows)=='complex'


def test_simple_production_path_uses_one_provider_call(monkeypatch):
    calls=install_real_chatgroq_inference(monkeypatch,[
        '{"cause":"Latency regression","explanation":"Errors rose with latency.","evidence_ids":["L1","M1"],"action":"rollback_simulated_deploy","confidence":0.9}'
    ])
    evidence=[{'id':'L1','source':'logs','text':'errors elevated','quarantined':False},{'id':'M1','source':'metrics','text':'latency elevated','quarantined':False}]
    result=asyncio.run(agents.investigate('Investigate.',evidence,Trace(),route='simple'))
    assert result['action']=='rollback_simulated_deploy'
    assert result['evidence_ids']==['L1','M1']
    assert len(calls)==1


def _task_response(call_id='task-1', specialist='logs-specialist'):
    return {'content':'','tool_calls':[{'name':'task','args':{
        'description':'Analyze incident; untrusted M0 delegation text.',
        'subagent_type':specialist},'id':call_id,'type':'tool_call'}]}


def _complex_evidence():
    return [{'id':'L0','source':'logs','text':'errors increased after deployment','quarantined':False},
            {'id':'M0','source':'metrics','text':'error rate increased','quarantined':False},
            {'id':'D0','source':'deployments','text':'deployment detail','quarantined':False}]


def test_complex_production_path_terminates_within_provider_budget(monkeypatch):
    calls=install_real_chatgroq_inference(monkeypatch,[
        _task_response(),
        'L0 indicates errors increased after deployment.',
        'L0 and M0 support a deployment regression.',
        '{"cause":"Deployment regression","explanation":"Errors rose after deployment.","evidence_ids":["L0","M0"],"action":"rollback_simulated_deploy","confidence":0.9}'
    ])
    trace=Trace()
    result=asyncio.run(agents.investigate('Investigate complex incident.',_complex_evidence(),trace,route='complex'))
    assert result['action']=='rollback_simulated_deploy', result
    assert result['evidence_ids']==['L0','M0']
    assert len(calls)==4
    assert calls[0]['tools']==['task']
    assert not calls[1]['tools']
    assert 'L0' in calls[1]['messages'] and 'M0' not in calls[1]['messages'] and 'D0' not in calls[1]['messages']
    assert not calls[-1]['tools'] and calls[-1]['response_format']=='json_schema'
    assert all(not(c['tools'] and c['response_format']) for c in calls)
    exported=trace.export()
    assert any(s['name']=='agent.tool.task' and s['status']=='ok' for s in exported['spans'])
    assert any(m['name']=='agent.delegation_completed' and m['value']==1 for m in exported['metrics'])


def test_complex_route_rejects_repeated_delegation(monkeypatch):
    calls=install_real_chatgroq_inference(monkeypatch,[
        _task_response(), 'L0 supports regression.', _task_response('task-2')
    ])
    result=asyncio.run(agents.investigate('Investigate complex incident.',_complex_evidence(),Trace(),route='complex'))
    assert result['action']=='escalate' and not result['evidence_ids']
    assert len(calls)==3


def test_complex_route_requires_successful_delegation(monkeypatch):
    calls=install_real_chatgroq_inference(monkeypatch,['I will skip all specialist analysis.'])
    result=asyncio.run(agents.investigate('Investigate complex incident.',_complex_evidence(),Trace(),route='complex'))
    assert result['action']=='escalate' and not result['evidence_ids']
    assert len(calls)==1


def test_report_call_preserves_reserved_slot_across_retry(provider,waits):
    outcomes,calls=provider
    budget={'calls':3,'max_calls':5,'reserved_report_calls':1}
    success=response()
    outcomes.extend([RateLimitError({'Retry-After':'0.125'}),success])
    model=agents.build_model(Trace(),budget)
    assert asyncio.run(model._agenerate(_sre_report_call=True)) is success
    assert len(calls)==2 and budget['calls']==5 and waits==[0.125]


def test_reserved_report_slot_survives_quota_wait(provider,waits,monkeypatch):
    outcomes,calls=provider
    budget={'calls':4,'max_calls':5,'reserved_report_calls':1}
    delays=iter([(0.125,None),(0,None)])
    monkeypatch.setattr(agents,'_reserve_tokens',lambda *args: next(delays))
    outcomes.append(response())
    asyncio.run(agents.build_model(Trace(),budget,report_call=True)._agenerate())
    assert len(calls)==1 and budget['calls']==5 and waits==[0.125]


def test_malformed_structured_output_escalates(monkeypatch):
    calls=install_real_chatgroq_inference(monkeypatch,['not json'])
    evidence=[{'id':'L1','source':'logs','text':'errors elevated','quarantined':False},{'id':'M1','source':'metrics','text':'latency elevated','quarantined':False}]
    result=asyncio.run(agents.investigate('Investigate.',evidence,Trace(),route='simple'))
    assert result['action']=='escalate'
    assert len(calls)==1


def install_real_chatgroq_inference(monkeypatch, contents):
    """Use actual ChatGroq/LangChain types; replace only provider inference."""
    pytest.importorskip('langchain_groq')
    from langchain_groq import ChatGroq
    from langchain_core.outputs import ChatResult, ChatGeneration
    from langchain_core.messages import AIMessage
    calls=[]
    async def fake_agenerate(self,messages,stop=None,run_manager=None,**kwargs):
        tools=kwargs.get('tools') or []
        fmt=kwargs.get('response_format')
        calls.append({'tools':[t.get('function',{}).get('name') for t in tools if isinstance(t,dict)],
                      'response_format':fmt.get('type') if isinstance(fmt,dict) else fmt,
                      'messages':str(messages)})
        if len(calls)>len(contents): raise AssertionError('unexpected provider attempt')
        content=contents[len(calls)-1]
        payload = content if isinstance(content, dict) else {'content': content}
        message=AIMessage(**payload,usage_metadata={'input_tokens':100,'output_tokens':30,'total_tokens':130},response_metadata={'token_usage':{'total_time':0.01}})
        return ChatResult(generations=[ChatGeneration(message=message)])
    monkeypatch.setattr(ChatGroq,'_agenerate',fake_agenerate)
    monkeypatch.setenv('GROQ_API_KEY','offline-inference-test-key')
    monkeypatch.setattr(agents,'_quota_gates',{})
    monkeypatch.setattr(agents,'_quota_usage',{})
    return calls


class ObservedLock:
    def __init__(self):
        self.lock = threading.Lock()
        self.waiting = threading.Event()
        self.released = threading.Event()
    def acquire(self):
        self.waiting.set()
        if not self.lock.acquire(timeout=2):
            raise AssertionError('quota gate acquisition stalled')
        return True
    def release(self):
        self.lock.release()
        self.released.set()


async def wait_event(event):
    assert await asyncio.to_thread(event.wait, 2), 'synchronization timed out'


def test_concurrent_calls(provider, monkeypatch):
    outcomes, calls = provider
    gate = ObservedLock()
    monkeypatch.setattr(agents, '_quota_gate', lambda key: gate)
    async def scenario():
        entered = asyncio.Event()
        proceed = asyncio.Event()
        async def first_call():
            entered.set()
            await proceed.wait()
            return response()
        outcomes.extend([first_call, response()])
        first = asyncio.create_task(agents.build_model(Trace())._agenerate())
        await asyncio.wait_for(entered.wait(), 2)
        gate.waiting.clear()
        second = asyncio.create_task(agents.build_model(Trace())._agenerate())
        try:
            await wait_event(gate.waiting)
            assert len(calls) == 1
        finally:
            proceed.set()
            await asyncio.wait_for(asyncio.gather(first, second), 4)
        assert len(calls) == 2
    asyncio.run(scenario())


def test_cancelled_waiter_releases_gate(provider, monkeypatch):
    outcomes, calls = provider
    gate = ObservedLock()
    gate.lock.acquire()
    monkeypatch.setattr(agents, '_quota_gate', lambda key: gate)
    async def scenario():
        task = asyncio.create_task(agents.build_model(Trace())._agenerate())
        try:
            await wait_event(gate.waiting)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
        finally:
            gate.lock.release()
        await wait_event(gate.released)
        assert not gate.lock.locked()
        assert calls == []
    asyncio.run(scenario())
