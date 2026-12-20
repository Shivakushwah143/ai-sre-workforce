"""Run AI SRE Workforce v0.2.1 locally with one backend worker and static React.
Save this file at the project root and run with the project's virtual environment.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / 'backend'
DIST = ROOT / 'frontend' / 'dist'
DATA = ROOT / 'data'


def main():
    from dotenv import load_dotenv
    import uvicorn
    from fastapi.staticfiles import StaticFiles

    if not (BACKEND / 'sre' / 'api.py').is_file():
        raise SystemExit('Save run_local.py in the project root next to backend and frontend.')
    if not (DIST / 'index.html').is_file():
        raise SystemExit('Frontend build missing. Run npm run build inside frontend.')
    if not (ROOT / '.env').is_file():
        raise SystemExit('Missing .env. Run scripts/init_env.py and configure Groq.')
    load_dotenv(ROOT / '.env', override=True)
    if not os.getenv('GROQ_API_KEY', '').strip():
        raise SystemExit('Configure GROQ_API_KEY in .env before starting.')
    engineer = os.getenv('SRE_ENGINEER_TOKEN', '')
    approver = os.getenv('SRE_APPROVER_TOKEN', '')
    if min(len(engineer), len(approver)) < 24 or engineer == approver:
        raise SystemExit('Distinct engineer and approver tokens are required in .env.')
    DATA.mkdir(exist_ok=True)
    os.environ['SRE_DB'] = str(DATA / 'sre.sqlite')
    os.environ['SRE_DATASET'] = str(ROOT / 'datasets' / 'incidents.json')
    os.environ['LANGSMITH_TRACING'] = 'false'
    # MCP launches Python modules from the backend directory.
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from sre.main import app

    # Existing API and health routes take precedence over the static fallback.
    app.mount('/', StaticFiles(directory=str(DIST), html=True), name='frontend')
    print('\n=== AI SRE Workforce / lightweight local mode ===', flush=True)
    print('Dashboard: http://127.0.0.1:8091', flush=True)
    print('Health:    http://127.0.0.1:8091/health', flush=True)
    print('Database:  ' + os.environ['SRE_DB'], flush=True)
    print('One worker; no Docker, Node dev server or reload. Ctrl+C to stop.', flush=True)
    uvicorn.run(app, host='127.0.0.1', port=8091, workers=1, reload=False, loop='asyncio')


if __name__ == '__main__':
    main()

