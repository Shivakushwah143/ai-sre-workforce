"""Bounded retries for explicitly retryable, read-only/idempotent operations."""
import asyncio
from .tracing import Trace

class TransientReadError(Exception):
    pass

async def retry_read(operation, trace: Trace, *, attempts=3, attempt_timeout=1., backoff=.025):
    if not 1 <= attempts <= 5 or not 0 < attempt_timeout <= 30 or not 0 <= backoff <= 1:
        raise ValueError('unsafe retry bounds')
    for n in range(attempts):
        try:
            with trace.span('read.attempt'):
                return await asyncio.wait_for(operation(),timeout=attempt_timeout)
        except (TransientReadError, TimeoutError):
            if n+1 == attempts:
                raise
            with trace.span('retry.backoff'):
                await asyncio.sleep(backoff * 2**n)
