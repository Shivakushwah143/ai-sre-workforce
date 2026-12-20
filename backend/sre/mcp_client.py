import asyncio,json,os,sys
from pathlib import Path
from .policy import require_investigation, Denied, sanitize_evidence, suspicious_evidence
from .retry import retry_read,TransientReadError
from .fixtures import PATH
from .otel import carrier
async def read_evidence(p,fixture,category,trace):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    tool='read_'+category
    require_investigation(p,p.tenant,tool)
    async def attempt():
        # Only safe environment variables are passed to subprocess; no Groq/API credentials.
        env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','LANG','LC_ALL','OTEL_EXPORTER_OTLP_ENDPOINT') if k in os.environ}
        env.update({'SRE_ALLOWED_FIXTURE':fixture,'SRE_DATASET':str(PATH.resolve()),'PYTHONUNBUFFERED':'1','OTEL_SERVICE_NAME':'ai-sre-mcp'})
        params=StdioServerParameters(command=sys.executable,args=['-m','sre.mcp_server'],env=env,
                                     cwd=Path(__file__).resolve().parents[1])
        try:
            with trace.span('mcp.'+tool):
                async with stdio_client(params) as (reader,writer):
                    async with ClientSession(reader,writer) as session:
                        with trace.span('mcp.initialize'): await session.initialize()
                        with trace.span('mcp.discover'):
                            result=await session.list_tools()
                            if tool not in {t.name for t in result.tools}: raise Denied('tool unavailable')
                        with trace.span('mcp.call'):
                            result=await session.call_tool(tool,{'fixture':fixture,'correlation':trace.id,'traceparent':carrier()})
                        if result.isError: raise Denied('MCP tool rejected request')
                        data=result.structuredContent or json.loads(result.content[0].text)
                        if 'result' in data and 'records' not in data: data=data['result']
                        if data['correlation']!=trace.id: raise Denied('trace mismatch')
                        trace.metric('mcp.server_ms',float(data['server_ms']))
                        records=[]
                        for r in data['records']:
                            text=sanitize_evidence(r['text']); quarantined=bool(r['quarantined']) or suspicious_evidence(text)
                            if r['source']!=category or not isinstance(r['id'],str) or len(r['id'])>20: raise Denied('invalid MCP record')
                            records.append({'id':r['id'],'source':category,'text':'[QUARANTINED]' if quarantined else text,'quarantined':quarantined})
                        return records
        except (OSError,ConnectionError) as exc: raise TransientReadError('MCP transport') from exc
    return await retry_read(attempt,trace,attempts=2,attempt_timeout=20,backoff=.1)
