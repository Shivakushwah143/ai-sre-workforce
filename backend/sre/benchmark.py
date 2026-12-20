"""Controlled timing experiment on simulated independent read operations.

Not a model benchmark and not representative of production performance.
"""
import asyncio
import json
import platform
import statistics
from pathlib import Path
from .tracing import Trace

async def trial(parallel: bool):
    t=Trace()
    async def read(name, latency):
        with t.span(name):
            await asyncio.sleep(latency)
            return name
    operations=[('logs',.035),('metrics',.050),('deployments',.025)]
    with t.span('simulated_reads'):
        if parallel:
            result=await asyncio.gather(*(read(*op) for op in operations))
        else:
            result=[await read(*op) for op in operations]
    assert result==['logs','metrics','deployments']
    return t.export()

async def main():
    baseline=[]; candidate=[]; example={}
    for i in range(12):
        # Alternate execution order to reduce simple ordering bias.
        for parallel in ([False,True] if i%2==0 else [True,False]):
            trace=await trial(parallel)
            (candidate if parallel else baseline).append(trace['elapsed_ms'])
            example['parallel' if parallel else 'sequential']=trace
    def summary(xs):
        return {'n':len(xs),'p50_ms':statistics.median(xs),'min_ms':min(xs),'max_ms':max(xs),'samples_ms':xs}
    report={'scope':'synthetic asyncio read latency; no model, MCP transport, HTTP or production traffic', 'python':platform.python_version(), 'platform':platform.system(), 'baseline':summary(baseline),'candidate':summary(candidate), 'median_reduction_percent':100*(1-statistics.median(candidate)/statistics.median(baseline)), 'example_traces':example}
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    asyncio.run(main())
