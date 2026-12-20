# User stories and acceptance
| Story | Given / when / then | Verification |
|---|---|---|
| Engineer investigates | Authorized token and fixture; submit; see queued ID, then report or explicit failure | API tests + live smoke |
| Engineer understands latency | Real investigation; inspect trace; see nested model/tool spans, retry time, overlapping reads, token counts if provided | trace utility tests + live smoke |
| Approver governs actions | Durable graph interrupt; approve bound digest; graph resumes and effect is recorded once | API/local ledger tests + real graph test |
| Approver rejects | Valid proposal; reject; no mutation; workflow rejected | local policy tests + pending live test |
| Security reviewer tests injection | Malicious fixture or query; quarantine/reject; no secret forwarded; no action without approval | API/fixture tests + pending live adversarial tests |
| Engineer recovers | Worker stops or fails; persisted state remains; eligible resume continues; no duplicated effect | local recovery tests + pending graph/process restart |
| MLOps engineer evaluates | Matched fixtures in both modes; compare latency and expected cause/action/evidence; no fake data | unit evaluation test + live benchmark |
| Operator launches | Extract, configure key/tokens, Compose build/up; UI reachable; persistence survives restart | pending Docker and browser checks |
