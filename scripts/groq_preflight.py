"""Check actual model capabilities via the same live adapter used by the workforce.
No credentials, prompts, or provider error bodies are emitted in the report.
"""
import asyncio, json, os, sys, time
from pathlib import Path
from importlib.metadata import version
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))

async def run():
    from sre.agents import build_model
    from sre.tracing import Trace
    from langchain_core.tools import StructuredTool
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    trace=Trace(); model=build_model(trace)
    def capability_echo(value: str) -> str:
        """Return the supplied public verification value."""
        return value
    tool=StructuredTool.from_function(capability_echo)
    request=HumanMessage(content='Call capability_echo with value exactly sre_probe. Do not answer before calling it.')
    result=await model.bind_tools([tool],tool_choice=tool.name).ainvoke([request])
    if len(result.tool_calls)!=1 or result.tool_calls[0]['name']!=tool.name or result.tool_calls[0]['args']!={'value':'sre_probe'}:
        raise RuntimeError('tool call contract mismatch')
    call=result.tool_calls[0]
    # Test tool round-trip using the same adapter, not merely provider availability.
    message=ToolMessage(content=tool.invoke(call['args']),tool_call_id=call['id'])
    final=await model.bind_tools([tool],tool_choice='none').ainvoke([request,result,message])
    if not isinstance(final.content,str) or not final.content.strip(): raise RuntimeError('empty tool result response')
    report=await model.bind(response_format={'type':'json_object'}).ainvoke([SystemMessage(content='Return JSON only.'),HumanMessage(content='Return exactly {"probe":"sre_probe"}')])
    if json.loads(report.content)!={'probe':'sre_probe'}: raise RuntimeError('JSON contract mismatch')
    return {'model':os.getenv('GROQ_MODEL','openai/gpt-oss-20b'),'sdk_versions':{p:version(p) for p in ('langchain-groq','groq','langchain','deepagents','langgraph','mcp')},'tool_call':True,'tool_roundtrip':True,'json_mode':True,'trace':trace.export()}

if __name__=='__main__':
    output=Path(os.getenv('SRE_PREFLIGHT_REPORT',str(ROOT/'reports/groq-preflight.json')))
    output.parent.mkdir(parents=True,exist_ok=True)
    if not os.getenv('GROQ_API_KEY'):
        output.write_text(json.dumps({'status':'blocked','reason':'GROQ_API_KEY is not configured'},indent=2)); raise SystemExit(2)
    try:
        report={'status':'passed',**asyncio.run(run())}
    except Exception as exc:
        report={'status':'failed','error_type':type(exc).__name__}
    output.write_text(json.dumps(report,indent=2));print('Groq capability preflight:',report['status'])
    raise SystemExit(0 if report['status']=='passed' else 1)
