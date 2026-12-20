import asyncio,os,secrets,time,logging,json
from pathlib import Path
from contextlib import asynccontextmanager,AsyncExitStack
from typing import Literal
from fastapi import FastAPI,Depends,HTTPException,Query,Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials
from pydantic import BaseModel,Field,ConfigDict
from .policy import Principal,Role,Denied,sanitize_evidence,suspicious_evidence,Proposal
from .runtime import Runtime
from .fixtures import cases
from .tracing import Trace
from .evaluation import Evaluation
from .judge import Grade
from .agents import model_connections

class Create(BaseModel):
    model_config=ConfigDict(extra='forbid')
    fixture:str=Field(max_length=80)
    query:str=Field(min_length=3,max_length=1000)
    mode:Literal['baseline','improved']='improved'
class Decision(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    digest:str=Field(pattern='^[a-f0-9]{64}$')
    approve:bool

class EvaluationReview(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    grade:Grade
    dataset_candidate:bool=False

def create_app(path=None, *, worker=True, identities=None):
    data=Path(path or os.getenv('SRE_DB','/data/sre.sqlite')); data.parent.mkdir(parents=True,exist_ok=True)
    store=Runtime(data); evaluation=Evaluation(store); bearer=HTTPBearer(auto_error=False)
    if identities is None:
        identities=[(os.getenv('SRE_ENGINEER_TOKEN',''),Principal('engineer','lab',Role.INVESTIGATOR)),(os.getenv('SRE_APPROVER_TOKEN',''),Principal('approver','lab',Role.APPROVER))]
        reviewer=os.getenv('SRE_EVALUATOR_TOKEN','')
        if reviewer:
            if len(reviewer)<24: raise RuntimeError('Evaluator token must have at least 24 characters')
            identities.append((reviewer,Principal('evaluator','lab',Role.EVALUATOR)))
    valid=[x for x in identities if len(x[0])>=24]
    if len({x[0] for x in valid})!=len(valid): raise RuntimeError('distinct tokens required')
    async def identity(creds:HTTPAuthorizationCredentials|None=Depends(bearer)):
        if creds:
            for token,p in valid:
                if secrets.compare_digest(creds.credentials,token): return p
        raise HTTPException(401,'Authentication required')
    async def auth(p=Depends(identity)):
        if p.role not in (Role.INVESTIGATOR,Role.APPROVER): raise Denied('incident access denied')
        return p
    async def loop():
        while True:
            i=store.claim()
            if not i: await asyncio.sleep(.3); continue
            try:
                from .workflow import execute
                await execute(store,i)
            except Exception as e: store.update(i,job='failed',error=type(e).__name__)
    @asynccontextmanager
    async def lifespan(app):
        tasks=[]; lock=None; resources=AsyncExitStack()
        try:
            if worker:
                if not {Role.INVESTIGATOR,Role.APPROVER} <= {p.role for _,p in valid}: raise RuntimeError('Configure distinct engineer and approver tokens, each at least 24 characters')
                lock=open(data.with_suffix('.worker.lock'),'a+b')
                if os.name == 'nt':
                    import msvcrt
                    lock.seek(0, os.SEEK_END)
                    if lock.tell() == 0:
                        lock.write(bytes([0]))
                        lock.flush()
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                store.recover()
                evaluation.recover()
                await resources.enter_async_context(model_connections())
                tasks.append(asyncio.create_task(loop()))
                if evaluation.sample_rate:
                    tasks.append(asyncio.create_task(evaluation.loop()))
            yield
        finally:
            try:
                for task in tasks:
                    task.cancel()
                if tasks:
                    await asyncio.gather(*tasks,return_exceptions=True)
            finally:
                try:
                    await resources.aclose()
                finally:
                    if lock:
                        lock.close()
    app=FastAPI(title='AI SRE Workforce',version='0.2.1-candidate',lifespan=lifespan); app.state.store=store
    @app.exception_handler(Denied)
    async def denied(request,exc): return JSONResponse(status_code=403,content={'detail':'Policy denied request'})
    @app.middleware('http')
    async def timing(request:Request,call_next):
        start=time.perf_counter(); response=await call_next(request); duration=(time.perf_counter()-start)*1000; response.headers['Server-Timing']=f'api;dur={duration:.3f}'; response.headers['Cache-Control']='no-store'; route=request.scope.get('route'); logging.getLogger('sre.api').info(json.dumps({'event':'http_request','method':request.method,'route':getattr(route,'path','unknown'),'status':response.status_code,'duration_ms':round(duration,3)})); return response
    @app.get('/health')
    async def health(): return {'status':'ok','groq_configured':bool(os.getenv('GROQ_API_KEY')),'worker_enabled':worker}
    @app.get('/api/me')
    def me(p=Depends(identity)): return {'subject':p.subject,'role':p.role,'tenant':p.tenant}
    @app.get('/api/evaluation')
    def eval_dashboard(p=Depends(identity)): return evaluation.dashboard(p)
    @app.get('/api/evaluation/dataset-candidates')
    def eval_candidates(offset:int=Query(default=0,ge=0),p=Depends(identity)):
        return evaluation.dataset_candidates(p,offset)
    @app.get('/api/evaluation/suites/{suite_id}/trials')
    def eval_trials(suite_id:str,offset:int=Query(default=0,ge=0,le=1000),p=Depends(identity)):
        return evaluation.trials(p,suite_id,offset)
    @app.get('/api/evaluation/jobs/{job_id}')
    def eval_snapshot(job_id:str,p=Depends(identity)): return evaluation.snapshot(p,job_id)
    @app.post('/api/evaluation/jobs/{job_id}/reviews',status_code=201)
    def eval_review(job_id:str,body:EvaluationReview,p=Depends(identity)):
        try:
            created=evaluation.review(p,job_id,body.grade,body.dataset_candidate)
        except ValueError:
            raise HTTPException(422,'Invalid review annotations') from None
        if not created: raise HTTPException(409,'Review already submitted')
        return {'accepted':True}
    @app.get('/api/fixtures')
    def fixtures(p=Depends(auth)): return [{k:c[k] for k in ('id','service','query')} for c in cases().values() if not c.get('evaluation_only')]
    @app.get('/api/incidents')
    def list_incidents(p=Depends(auth)): return store.list_runs(p)
    @app.post('/api/incidents',status_code=202)
    def create(body:Create,p=Depends(auth)):
        case=cases().get(body.fixture)
        if not case or case.get('evaluation_only'): raise HTTPException(404,'Unknown fixture')
        if suspicious_evidence(body.query) or sanitize_evidence(body.query)!=body.query: raise Denied('unsafe query')
        start=time.perf_counter_ns(); trace=Trace()
        with trace.span('api.incident_submit'): i=store.submit(p,case,body.query,body.mode)
        store.save_trace(i,trace.export()); return {'id':i}
    @app.get('/api/incidents/{i}')
    def detail(i:str,p=Depends(auth)):
        d=store.detail(p,i)
        if d['status']=='awaiting_approval' and d['run']['job']=='waiting': d['proposal_digest']=Proposal(i,d['tenant'],d['action'],d['service'],d['revision']).digest()
        return d
    @app.post('/api/incidents/{i}/decision',status_code=202)
    def decide(i:str,body:Decision,p=Depends(auth)):
        d=store.detail(p,i)
        if d['run']['job']!='waiting': raise Denied('not awaiting graph interrupt')
        trace=Trace()
        with trace.span('api.approval'):
            trace.metric('approval_wait_ms',store.decide_bound(p,i,body.digest,body.approve))
        store.save_trace(i,trace.export()); return {'accepted':True}
    @app.post('/api/incidents/{i}/resume',status_code=202)
    def resume(i:str,p=Depends(auth)): store.requeue(p,i); return {'accepted':True}
    @app.get('/api/benchmark')
    def benchmark(p=Depends(auth)):
        from statistics import median,quantiles
        rows=store.list_runs(p); result={}
        for mode in ('baseline','improved'):
            samples=[]
            for row in rows:
                if row['mode']!=mode or row['job'] not in ('waiting','done'): continue
                d=store.detail(p,row['id']); spans=[s for t in d['traces'] for s in t['spans'] if s['name']=='workflow.collect_evidence' and s['status']=='ok']
                if spans: samples.append({'id':row['id'],'fixture':row['fixture'],'collection_ms':spans[0]['duration_ms'],'active_ms':sum(t['elapsed_ms'] for t in d['traces']),'query':d['run']['query'],'evaluation':d['evaluation']})
            vals=sorted(s['collection_ms'] for s in samples)
            import math
            result[mode]={'n':len(vals),'median_collection_ms':median(vals) if vals else None,'p95_collection_ms':vals[math.ceil(.95*len(vals))-1] if vals else None,'samples':samples}
        return result
    return app
