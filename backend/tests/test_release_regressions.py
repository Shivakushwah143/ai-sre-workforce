import concurrent.futures
import pytest
from sre.fixtures import cases
from sre.policy import Principal,Role,Denied
from sre.runtime import Runtime

def test_approval_and_requeue_commit_together(tmp_path):
    s=Runtime(tmp_path/'test.sqlite');e=Principal('e','t',Role.INVESTIGATOR);a=Principal('a','t',Role.APPROVER)
    i=s.submit(e,cases()['deploy-regression'],'investigate','improved');s.claim()
    prop=s.propose_once(e,i,'rollback_simulated_deploy')
    with pytest.raises(Denied):s.decide_bound(a,i,prop.digest(),True)
    assert s.inspect(e,i)['status']=='awaiting_approval'
    s.update(i,job='waiting')
    # Two concurrent decisions may not both win.
    def decide():
        try:s.decide_bound(a,i,prop.digest(),True);return True
        except Denied:return False
    with concurrent.futures.ThreadPoolExecutor(2) as pool: outcomes=list(pool.map(lambda _:decide(),range(2)))
    assert sorted(outcomes)==[False,True]
    assert s.get_run(i)['job']=='queued' and s.inspect(e,i)['status']=='approved'
    assert sum(x['event']=='approved' for x in s.inspect(e,i)['audit'])==1

def test_approval_queue_transaction_rollback(tmp_path):
    s=Runtime(tmp_path/'test.sqlite');e=Principal('e','t',Role.INVESTIGATOR);a=Principal('a','t',Role.APPROVER)
    i=s.submit(e,cases()['deploy-regression'],'investigate','improved');s.claim();prop=s.propose_once(e,i,'rollback_simulated_deploy');s.update(i,job='waiting')
    import sqlite3
    with s.tx() as c:c.execute("CREATE TRIGGER fail_queue BEFORE UPDATE OF job ON runs WHEN NEW.job='queued' BEGIN SELECT RAISE(ABORT,'test crash'); END")
    with pytest.raises(sqlite3.DatabaseError):s.decide_bound(a,i,prop.digest(),True)
    assert s.inspect(e,i)['status']=='awaiting_approval' and s.get_run(i)['job']=='waiting'
    assert not any(x['event']=='approved' for x in s.inspect(e,i)['audit'])

def test_otel_sdk_propagation(tmp_path):
    # Subprocess avoids polluting the application-global tracer provider in pytest.
    import subprocess,sys,textwrap
    code=textwrap.dedent('''
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
        from sre import otel
        provider=TracerProvider(); exporter=InMemorySpanExporter();provider.add_span_processor(SimpleSpanProcessor(exporter));trace.set_tracer_provider(provider)
        otel._initialized=True
        with otel.span('workflow.collect_evidence','correlation') as parent:
            header=otel.carrier()
            assert header.startswith('00-')
            with otel.remote_span('mcp.server.read_logs',header,'correlation'):
                pass
        spans={s.name:s for s in exporter.get_finished_spans()}
        outer=spans['workflow.collect_evidence'];inner=spans['mcp.server.read_logs']
        assert outer.context.trace_id==inner.context.trace_id
        assert inner.parent.span_id==outer.context.span_id
        assert inner.attributes['sre.correlation_id']=='correlation'
    ''')
    pytest.importorskip('opentelemetry.sdk.trace')
    p=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True,timeout=20)
    assert p.returncode==0,p.stderr

def test_gate_runner_redacts_and_marks_skips(tmp_path):
    import importlib.util,sys,json,os
    from pathlib import Path
    p=Path(__file__).resolve().parents[2]/'scripts/release_verify.py';spec=importlib.util.spec_from_file_location('release_verify_test',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    secret='gsk_testexample_privatevalue';g=m.Gates(tmp_path,dict(os.environ,GROQ_API_KEY=secret))
    assert not g.run('skipped',[sys.executable,'-c',f'print({secret!r});print("2 passed, 1 skipped")'],strict_skips=True)
    assert g.rows['skipped']['status']=='blocked';assert secret not in (tmp_path/'skipped.txt').read_text()
    assert g.run('passed',[sys.executable,'-c','import os; assert not os.getenv("GROQ_API_KEY"); print("2 passed")'],strict_skips=True)
    assert json.loads((tmp_path/'gates.json').read_text())['status']=='not_verified'
