"""Metrics over persisted outcomes. Missing measurements remain null."""
from collections import Counter
from math import ceil, comb
from statistics import mean, pvariance


def span_time(traces, names=None):
    def union(intervals):
        duration, until = 0, 0
        for low, high in sorted(intervals):
            duration += max(0, high - max(until, low))
            until = max(until, high)
        return duration

    legacy_ns = 0
    aligned = []
    for trace in traces:
        intervals = [(span["start_ns"], span["end_ns"]) for span in trace["spans"]
                     if names is None or span.get("name") in names]
        origin = trace.get("origin_unix_ns")
        if origin is None:
            legacy_ns += union(intervals)
        else:
            aligned.extend((origin + low, origin + high) for low, high in intervals)
    return (legacy_ns + union(aligned)) / 1e6


def timing(traces, audit):
    metrics = Counter()
    for trace in traces:
        for metric in trace["metrics"]:
            metrics[metric["name"]] += metric["value"]
    components = {
        "analysis_ms": {"workflow.analyze"},
        "collection_ms": {"workflow.collect_evidence"},
        "simulated_tool_ms": {"evaluation.simulated_read"},
        "provider_cooldown_ms": {"groq.provider_cooldown_wait"},
        "mcp_protocol_init_ms": {"mcp.initialize", "mcp.discover"},
        "mcp_tool_ms": {"mcp.call"},
        "local_quota_ms": {"groq.token_budget_wait"},
        "retry_backoff_ms": {"groq.retry_backoff"},
        "provider_roundtrip_ms": {"groq.inference"},
    }
    names = {span.get("name") for trace in traces for span in trace["spans"]}
    proposed = next((event["at"] for event in audit if event["event"] == "proposed"), None)
    decided = next((event["at"] for event in audit if event["event"] in {"approved", "rejected"}), None)
    return {
        "active_ms": span_time(traces),
        "approval_wait_ms": metrics.get("approval_wait_ms",
            max(0, (decided - proposed) * 1000) if decided is not None and proposed is not None else None),
        **{name: metrics.get(name) for name in ("input_tokens", "output_tokens", "total_tokens")},
        "components_ms": {**{key: span_time(traces, spans) if spans & names else None
                             for key, spans in components.items()},
                          "client_gate_ms": metrics.get("groq.client_gate_ms")},
        "provider_ms": {key: metrics.get(f"groq.{key}_ms")
                        for key in ("queue_time", "prompt_time", "completion_time", "total_time")},
        "retry_count": metrics.get("groq.retry_attempt", 0),
        "provider_throttles": metrics.get("groq.provider_throttle", 0),
        "provider_retry_after_ms": [metric["value"] for trace in traces for metric in trace["metrics"]
                                    if metric["name"] == "groq.provider_retry_after_ms"],
        "provider_attempts": sum(span.get("name") == "groq.inference"
                                 for trace in traces for span in trace["spans"]),
    }


def summarize(rows, k):
    n = len(rows)
    successes = sum(row["success"] for row in rows)
    times = sorted(row["active_ms"] for row in rows if row.get("active_ms") is not None)
    return {
        "n": n, "k": k, "task_success_rate": successes / n if n else None,
        "success_variance": pvariance([int(row["success"]) for row in rows]) if n else None,
        "pass_at_k": 1 - comb(n - successes, k) / comb(n, k) if n >= k else None,
        "pass_pow_k": comb(successes, k) / comb(n, k) if n >= k else None,
        "failures": dict(Counter(reason for row in rows for reason in row["failures"])),
        "latency_samples": len(times),
        **{f"p{p}_active_ms": times[ceil(len(times) * p / 100) - 1] if times else None for p in (50, 95, 99)},
    }


def agreement(pairs, dimensions):
    return {key: {
        "n": len(pairs),
        "exact_agreement": mean(a[key] == b[key] for a, b in pairs) if pairs else None,
        "mean_absolute_error": mean(abs(a[key] - b[key]) for a, b in pairs) if pairs else None,
        "judge_bias": mean(b[key] - a[key] for a, b in pairs) if pairs else None,
    } for key in dimensions}


def quality_window(grades, dimensions):
    scores = [mean(grade[key] for key in dimensions) for grade in grades[:40]]
    recent = mean(scores[:20]) if scores else None
    delta = recent - mean(scores[20:]) if len(scores) == 40 else None
    return {"n": len(scores), "recent_mean": recent, "drift_delta": delta,
            "drift_alert": delta <= -.25 if delta is not None else None}
