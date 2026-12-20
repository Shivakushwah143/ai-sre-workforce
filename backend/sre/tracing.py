"""Actual in-process timings, safe span metadata, explicit parent relationships.

Spans are persisted by an optional sink and bridged to optional OTLP.
Do not sum overlapping spans as wall time.
"""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, asdict
from time import perf_counter_ns, time_ns
from threading import Lock
from uuid import uuid4
from . import otel

@dataclass(frozen=True)
class Span:
    id: str
    parent_id: str | None
    name: str
    start_ns: int
    end_ns: int
    status: str
    error_type: str | None

class Trace:
    def __init__(self, sink=None):
        self.id = uuid4().hex
        self.origin = perf_counter_ns()
        self.origin_unix_ns = time_ns()
        self._parent = ContextVar('parent_'+self.id,default=None)
        self._lock = Lock()
        self._spans: list[Span] = []
        self._metrics = []
        self.sink = sink

    def metric(self,name,value):
        with self._lock: self._metrics.append({"name":name,"value":value,"parent_id":self._parent.get()})

    @contextmanager
    def span(self,name: str):
        # Caller must provide static operation names, never raw prompts or secrets.
        i,parent,start = uuid4().hex,self._parent.get(),perf_counter_ns()-self.origin
        token = self._parent.set(i)
        status,error = 'ok',None
        try:
            with otel.span(name,self.id):
                yield
        except BaseException as exc:
            status,error = ('cancelled' if isinstance(exc,asyncio.CancelledError) else 'error'),type(exc).__name__
            raise
        finally:
            end = perf_counter_ns()-self.origin
            self._parent.reset(token)
            with self._lock:
                self._spans.append(Span(i,parent,name,start,end,status,error))
            if self.sink: self.sink(self.export())

    def export(self):
        with self._lock:
            spans = sorted(self._spans,key=lambda s:s.start_ns)
            metrics = list(self._metrics)
        return {'trace_id':self.id,'origin_unix_ns':self.origin_unix_ns,'metrics':metrics,'spans':[dict(asdict(s),duration_ms=(s.end_ns-s.start_ns)/1e6) for s in spans], 'elapsed_ms':(max((s.end_ns for s in spans),default=0)-min((s.start_ns for s in spans),default=0))/1e6}
