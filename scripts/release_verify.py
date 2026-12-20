"""Fail-closed release gates. Runs independent checks after a blocker and records evidence.
Full mode needs Python 3.12, uv, Node 22, Docker Compose and registry access.
No real credentials or resolved lockfiles are fabricated. An isolated Compose project
is used and only its disposable test volume is removed on cleanup.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, platform, re, secrets, shutil, subprocess, sys, time, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def read_env():
    env=dict(os.environ)
    if (ROOT/'.env').exists():
        for line in (ROOT/'.env').read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k,v=line.split('=',1)
                if re.fullmatch(r'[A-Z_][A-Z0-9_]*',k.strip()): env.setdefault(k.strip(),v.strip().strip('"\''))
    return env

class Gates:
    def __init__(self,report,env):
        self.dir=report;report.mkdir(parents=True,exist_ok=True);self.env=env;self.rows={}
        self.redact=[env.get(k,'') for k in ('GROQ_API_KEY','SRE_ENGINEER_TOKEN','SRE_APPROVER_TOKEN','SRE_EVALUATOR_TOKEN')]
        # Registry/build/test subprocesses must not inherit the live API key by default.
        self.safe_env={**env,'GROQ_API_KEY':''}
        self.safe_env.pop('SRE_ENGINEER_TOKEN',None);self.safe_env.pop('SRE_APPROVER_TOKEN',None)
        self.safe_env.pop('SRE_EVALUATOR_TOKEN',None)
    def record(self,name,status,reason='',**kw):
        self.rows[name]={'status':status,'reason':reason,**kw}
        self.save();print(f'{name}: {status}'+(f' ({reason})' if reason else ''),flush=True)
        return status=='passed'
    def save(self):
        (self.dir/'gates.json').write_text(json.dumps({'status':'passed' if self.rows and all(x['status']=='passed' for x in self.rows.values()) else 'not_verified','python':platform.python_version(),'platform':platform.platform(),'gates':self.rows},indent=2))
    def block(self,name,reason):return self.record(name,'blocked',reason)
    def run(self,name,cmd,cwd=ROOT,timeout=600,env=None,strict_skips=False):
        start=time.monotonic();safe='';code=None;reason='';status='failed'
        try:
            p=subprocess.run(cmd,cwd=cwd,env=self.safe_env if env is None else env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',timeout=timeout)
            safe=p.stdout;code=p.returncode
            if not code:
                if strict_skips and re.search(r'\b[1-9]\d* skipped\b',safe):reason='mandatory tests skipped';status='blocked'
                else:status='passed'
            else:reason=f'exit {code}'
        except FileNotFoundError:status='blocked';reason='executable unavailable'
        except subprocess.TimeoutExpired as exc:
            safe=(exc.stdout or b'');safe=safe.decode(errors='replace') if isinstance(safe,bytes) else safe;reason='timeout';status='failed'
        for value in self.redact:
            if value:safe=safe.replace(value,'[REDACTED]')
        safe=re.sub(r'(?i)gsk_[a-z0-9_-]{8,}','[REDACTED]',safe)
        path=self.dir/(name+'.txt');path.write_text(safe)
        return self.record(name,status,reason,exit_code=code,seconds=round(time.monotonic()-start,3),log=path.name)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--full',action='store_true');parser.add_argument('--report-dir',type=Path,default=ROOT/'reports/release-gates');args=parser.parse_args()
    env=read_env();env.update({'LANGSMITH_TRACING':'false','PYTHONUNBUFFERED':'1','SRE_PREFLIGHT_REPORT':str(args.report_dir.resolve()/'groq-preflight.json'),'SRE_LIVE_REPORT':str(args.report_dir.resolve()/'live-smoke.json')})
    # Always use independent ephemeral test identities. Never reuse production/user tokens.
    env.update({'SRE_ENGINEER_TOKEN':secrets.token_urlsafe(32),'SRE_APPROVER_TOKEN':secrets.token_urlsafe(32),'SRE_EVALUATOR_TOKEN':'','SRE_EVAL_SAMPLE_RATE':'0','SRE_REQUIRE_LOCKS':'1','SRE_HOST_PORT':os.getenv('SRE_VERIFY_PORT','18080')})
    env['SRE_URL']='http://127.0.0.1:'+env['SRE_HOST_PORT'];g=Gates(args.report_dir.resolve(),env)
    py=sys.executable; npm=shutil.which('npm');docker=shutil.which('docker')
    if not args.full:
        g.run('local_python',[py,'-m','pytest','-q','-rs'],ROOT/'backend',strict_skips=True)
        if npm:g.run('frontend_unit',[npm,'test'],ROOT/'frontend')
        else:g.block('frontend_unit','npm unavailable')
        for gate in ('dependency_locks','framework_integration','groq_preflight','frontend_build','docker_build','docker_start','live_evaluation','browser_e2e','restart_persistence','approved_documentation'):
            g.block(gate,'full release verification not requested')
        return 1
    python_lock_ok=g.run('python_locks',['bash','scripts/resolve_locks.sh','--python'],timeout=900) if shutil.which('uv') else g.block('python_locks','uv required')
    npm_lock_ok=g.run('npm_lock',['bash','scripts/resolve_locks.sh','--frontend'],timeout=300) if npm else g.block('npm_lock','npm required')
    lock_ok=python_lock_ok and npm_lock_ok
    locked=[]
    if python_lock_ok:locked += [ROOT/'backend/requirements.lock.txt',ROOT/'backend/requirements-dev.lock.txt']
    if npm_lock_ok:locked += [ROOT/'frontend/package-lock.json']
    if locked:g.record('lock_integrity','passed',sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in locked})
    python_ok=False;node_ok=False
    if python_lock_ok and sys.version_info[:2]==(3,12):
        venv=ROOT/'.verify-venv'; made=g.run('python_venv',[py,'-m','venv',str(venv)])
        if made:
            py=str(venv/('Scripts/python.exe' if os.name=='nt' else 'bin/python'))
            python_ok=g.run('python_install',[py,'-m','pip','install','--require-hashes','-r','backend/requirements-dev.lock.txt'],timeout=900)
            if python_ok:python_ok=g.run('python_pip_check',[py,'-m','pip','check'])
    else:g.block('python_install','resolved locks and Python 3.12 required')
    if npm_lock_ok and npm:node_ok=g.run('npm_ci',[npm,'ci','--no-audit','--no-fund'],ROOT/'frontend',timeout=900)
    else:g.block('npm_ci','resolved npm lock required')
    if python_ok:
        # Real framework tests use actual libraries with isolated model boundary test doubles; live Groq is a separate gate.
        g.run('framework_integration',[py,'-m','pytest','-q','-rs','-k','not test_live_groq_deep_agents'],ROOT/'backend',strict_skips=True)
    else:
        g.run('local_python',[sys.executable,'-m','pytest','-q','-rs'],ROOT/'backend',strict_skips=True)
        g.block('framework_integration','dependency install not verified')
    if python_ok and env.get('GROQ_API_KEY'):
        eval_db = g.dir / 'agent-evaluation.sqlite'
        evaluation_env={**env,'GROQ_WORKFLOW_DEADLINE_SECONDS':os.getenv('SRE_RELEASE_AGENT_DEADLINE','65')}
        g.run('agent_evaluation_live', [py, '-m', 'sre.evaluation_suite',
              '--live', '--db', str(eval_db), '--report', str(g.dir / 'agent-evaluation.json'),
              '--trial-budget', '18', '--wall-budget', '480', '--timeout', '68',
              '--max-p95', os.getenv('SRE_RELEASE_MAX_P95_MS','45000'),
              '--min-success', os.getenv('SRE_RELEASE_MIN_SUCCESS', '0.85')],
              ROOT/'backend', timeout=510, env=evaluation_env)
        g.run('groq_preflight',[py,'scripts/groq_preflight.py'],timeout=180,env=env)
        g.run('live_agent_integration',[py,'-m','pytest','-q','-rs','tests/test_framework_integration.py::test_live_groq_deep_agents'],ROOT/'backend',timeout=240,strict_skips=True,env=env)
    else:
        g.block('agent_evaluation_live','live key and installed frameworks required')
        g.block('groq_preflight','live key and installed frameworks required');g.block('live_agent_integration','live key and installed frameworks required')
    if npm:g.run('frontend_unit',[npm,'test'],ROOT/'frontend')
    if node_ok:
        g.run('frontend_build',[npm,'run','build'],ROOT/'frontend')
        browser_ok=g.run('playwright_install',[npm,'exec','--','playwright','install','--with-deps','chromium'],ROOT/'frontend',timeout=900)
    else:
        g.block('frontend_build','npm ci not verified');browser_ok=g.block('playwright_install','npm ci not verified')
    if python_ok and browser_ok:
        g.run('evaluation_browser',[npm,'run','test:evaluation'],ROOT/'frontend',timeout=90,
              env={**g.safe_env,'SRE_E2E_PYTHON':py})
    else:
        g.block('evaluation_browser','installed browser and Python frameworks required')
    compose=[];started=False;build_ok=False;compose_build_env={**env,'GROQ_API_KEY':''}
    if docker and g.run('docker_engine',[docker,'info','--format','{{.ServerVersion}}']):
        compose=[docker,'compose','-p','sre-verify-'+uuid.uuid4().hex[:10]]
        config_ok=g.run('compose_config',compose+['config','--quiet'],env=compose_build_env)
        if config_ok and lock_ok:build_ok=g.run('docker_build',compose+['build'],timeout=1800,env=compose_build_env)
        else:g.block('docker_build','Compose config and resolved locks required')
    else:
        if not docker:g.block('docker_engine','Docker executable unavailable')
        g.block('docker_build','Docker engine unavailable')
    try:
        if build_ok:started=g.run('docker_start',compose+['up','-d','--wait','--wait-timeout','120'],timeout=180,env=env)
        else:g.block('docker_start','container build not verified')
        if started:
            g.run('container_http',[sys.executable,'scripts/container_http_smoke.py'],timeout=60,env=compose_build_env)
        else:g.block('container_http','Compose startup not verified')
        if started and env.get('GROQ_API_KEY'):
            live=g.run('live_evaluation',[sys.executable,'scripts/live_smoke.py'],timeout=3600,env=compose_build_env)
            if browser_ok:g.run('browser_e2e',[npm,'run','test:e2e'],ROOT/'frontend',timeout=600,strict_skips=True,env={**compose_build_env,'SRE_E2E_PYTHON':py})
            else:g.block('browser_e2e','browser install not verified')
            if live:
                restart=g.run('container_restart',compose+['restart','backend'],timeout=120,env=env)
                if restart:g.run('restart_persistence',[sys.executable,'scripts/container_http_smoke.py','--check-persistence'],timeout=90,env=compose_build_env)
                else:g.block('restart_persistence','container restart failed')
            else:g.block('restart_persistence','live evaluation did not pass')
        else:
            for gate in ('live_evaluation','browser_e2e','restart_persistence'):g.block(gate,'Compose startup and Groq key required')
    finally:
        if compose and build_ok:g.run('isolated_cleanup',compose+['down','-v','--remove-orphans'],timeout=180,env=compose_build_env)
    # Approval of source requirements is a human review gate; never infer it from 13 generated filenames.
    g.block('approved_documentation','original v0.2 package and seven improvements require source reconciliation and recorded approval')
    return 0 if all(v['status']=='passed' for v in g.rows.values()) else 1
if __name__=='__main__':raise SystemExit(main())
