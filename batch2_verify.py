"""AI SRE Workforce v0.2.1: portable worker lock patch and local integration checks.
Run with the project's virtual environment Python, from the project root.
"""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path.cwd().resolve()
API = ROOT / 'backend' / 'sre' / 'api.py'
OLD = '''        if worker:
            if len(valid)!=2: raise RuntimeError('Configure distinct engineer and approver tokens, each at least 24 characters')
            import fcntl
            lock=open(data.with_suffix('.worker.lock'),'a'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            store.recover(); task=asyncio.create_task(loop())
        try: yield
        finally:
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError): await task
            if lock: lock.close()
'''
NEW = '''        try:
            if worker:
                if len(valid)!=2: raise RuntimeError('Configure distinct engineer and approver tokens, each at least 24 characters')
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
                task=asyncio.create_task(loop())
            yield
        finally:
            try:
                if task:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            finally:
                if lock:
                    lock.close()
'''


def patch():
    source = API.read_text(encoding='utf-8')
    if OLD in source:
        updated = source.replace(OLD, NEW, 1)
        compile(updated, str(API), 'exec')
        backup = API.with_suffix('.py.bak')
        if not backup.exists():
            backup.write_bytes(API.read_bytes())
        API.write_text(updated, encoding='utf-8')
        print('Portable worker-lock patch applied; original saved as api.py.bak', flush=True)
    elif NEW in source:
        print('Worker-lock patch already applied', flush=True)
    else:
        raise RuntimeError('Unexpected api.py version; no changes made')


def main():
    print('\n=== 1. Windows compatibility ===', flush=True)
    patch()
    sys.path.insert(0, str(ROOT / 'backend'))
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env', override=True)
    os.chdir(ROOT / 'backend')
    print('\n=== 2. FastAPI and worker lock ===', flush=True)
    from fastapi.testclient import TestClient
    from sre.api import create_app
    from sre.policy import Principal, Role
    engineer = Principal('engineer', 'lab', Role.INVESTIGATOR)
    approver = Principal('approver', 'lab', Role.APPROVER)
    identities = [('e' * 32, engineer), ('a' * 32, approver)]
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp) / 'test.sqlite'
        with TestClient(create_app(db, identities=identities)) as client:
            response = client.get('/health')
            assert response.status_code == 200, response.status_code
            assert response.json()['worker_enabled'] is True
            print('FastAPI health passed:', response.json(), flush=True)
            try:
                with TestClient(create_app(db, identities=identities)):
                    raise AssertionError('Duplicate worker was allowed')
            except OSError as exc:
                # Only accept a lock contention error, not arbitrary startup I/O failures.
                import errno
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) and getattr(exc, 'winerror', None) not in (32, 33):
                    raise
                print('Duplicate worker correctly blocked', flush=True)
        with TestClient(create_app(db, identities=identities)) as client:
            assert client.get('/health').status_code == 200
            print('Worker restart passed', flush=True)
    print('\n=== 3. Real MCP integration ===', flush=True)
    from sre.mcp_client import read_evidence
    from sre.tracing import Trace
    result = asyncio.run(read_evidence(engineer, 'injection-regression', 'logs', Trace()))
    assert result and any(r['quarantined'] and r['text'] == '[QUARANTINED]' for r in result)
    print('MCP records retrieved:', len(result), flush=True)
    print('Prompt injection quarantine passed', flush=True)
    print('\n=== 4. Groq compatibility ===', flush=True)
    if os.getenv('GROQ_API_KEY', '').strip():
        subprocess.run([sys.executable, str(ROOT / 'scripts' / 'groq_preflight.py')], cwd=ROOT, check=True)
    else:
        print('Groq verification pending: configure GROQ_API_KEY in .env', flush=True)
        print('LOCAL BATCH 2 CHECKS PASSED; GROQ PENDING', flush=True)
        return
    print('\n=== BATCH 2 COMPLETED ===', flush=True)


if __name__ == '__main__':
    main()
