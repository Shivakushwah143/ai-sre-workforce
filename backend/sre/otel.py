"""Optional OTel exporter; local trace ledger works without a collector."""
import os
from contextlib import contextmanager
_initialized=False

def initialize():
    global _initialized
    if _initialized or not os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT'): return
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    provider=TracerProvider(resource=Resource.create({'service.name':os.getenv('OTEL_SERVICE_NAME','ai-sre-backend')}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider);_initialized=True

@contextmanager
def span(name,incident=None):
    if not _initialized: yield None;return
    from opentelemetry import trace
    with trace.get_tracer('sre').start_as_current_span(name,record_exception=False,set_status_on_exception=False) as current:
        if incident: current.set_attribute('sre.correlation_id',incident)
        try: yield current
        except BaseException:
            current.set_status(trace.Status(trace.StatusCode.ERROR));raise

def carrier():
    if not _initialized:return ''
    from opentelemetry.propagate import inject
    c={};inject(c);return c.get('traceparent','')

@contextmanager
def remote_span(name,traceparent,correlation):
    if not _initialized:yield;return
    from opentelemetry import trace,context
    from opentelemetry.propagate import extract
    token=context.attach(extract({'traceparent':traceparent}))
    try:
        with span(name,correlation):yield
    finally:context.detach(token)
