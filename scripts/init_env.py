from pathlib import Path
from secrets import token_urlsafe
p=Path(__file__).resolve().parents[1]/'.env'
if p.exists(): raise SystemExit('.env exists; not overwritten')
p.write_text('GROQ_API_KEY=\nGROQ_MODEL=openai/gpt-oss-20b\nSRE_ENGINEER_TOKEN='+token_urlsafe(32)+'\nSRE_APPROVER_TOKEN='+token_urlsafe(32)+'\n')
try: p.chmod(0o600)
except OSError: pass
print('Created .env. Add Groq key and use the generated role tokens in local UI.')
