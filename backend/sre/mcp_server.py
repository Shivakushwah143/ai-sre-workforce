"""Real MCP stdio server, read-only and isolated from Groq credentials."""
from time import perf_counter_ns
from mcp.server.fastmcp import FastMCP
from .fixtures import safe_records
from .policy import Denied
import os, re
from .otel import initialize,remote_span
initialize()
server=FastMCP('sre-simulation-evidence')
async def read(category,fixture,correlation,traceparent):
    if fixture!=os.environ.get('SRE_ALLOWED_FIXTURE') or not re.fullmatch(r'[a-f0-9]{32}',correlation): raise Denied('fixture scope denied')
    start=perf_counter_ns()
    with remote_span('mcp.server.read_'+category,traceparent,correlation):
        return {'records':safe_records(fixture,category),'correlation':correlation,'server_ms':(perf_counter_ns()-start)/1e6}
@server.tool()
async def read_logs(fixture:str,correlation:str,traceparent:str="")->dict:
    """Read scoped synthetic application logs."""
    return await read('logs',fixture,correlation,traceparent)
@server.tool()
async def read_metrics(fixture:str,correlation:str,traceparent:str="")->dict:
    """Read scoped synthetic metrics."""
    return await read('metrics',fixture,correlation,traceparent)
@server.tool()
async def read_deployments(fixture:str,correlation:str,traceparent:str="")->dict:
    """Read scoped synthetic deployment records."""
    return await read('deployments',fixture,correlation,traceparent)
if __name__=='__main__': server.run(transport='stdio')
