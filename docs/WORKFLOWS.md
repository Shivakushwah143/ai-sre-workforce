# Workflow and state transitions
```mermaid
flowchart TD
 A[Submit] --> B[Detect]
 B --> C[Collect evidence: sequential or parallel MCP reads]
 C --> D[Deep Agents investigation + report]
 D --> E{Validated action?}
 E -->|Escalate| X[Escalated]
 E -->|Allowed simulation| F[Persist proposal]
 F --> G[LangGraph interrupt]
 G --> H{Independent approval}
 H -->|Reject| Y[Rejected]
 H -->|Approve| I[Atomic simulation effect + receipt]
 I --> J{Verify health}
 J -->|Healthy| K[Resolved]
 J -->|Unhealthy| X
```
Any unhandled node failure marks the job failed; eligible resume starts at the durable checkpoint. A job may be queued, running, waiting, done or failed; incident effect status is separate. On startup interrupted running jobs requeue within a 3-claim limit; approval committed while waiting is reconciled. Proposal replay accepts only the identical action; receipt replay returns same result. No live production action, no unbounded autonomous retry or automatic second remediation.
