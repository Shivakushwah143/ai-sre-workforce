# Product requirements (reconstructed candidate)
## Purpose
Enable SREs and applied AI engineers to investigate simulated production failures and inspect how autonomous agents and controlled workflows behave. Primary learning outcomes: workflow coordination, tool boundaries, governance, latency diagnosis and evaluation. SynTask remains the separate DevOps portfolio project; no new Kubernetes, Terraform or real production remediation is required here.
## Personas and journeys
Engineer creates incident, monitors workflow, reads cited findings and resumes eligible failed jobs. Independent approver inspects proposal and approves or rejects. MLOps engineer compares latency traces and evaluation results. Security reviewer inspects audit history and validates tool boundaries.
## Required scope
All R01–R19 in ACCEPTANCE_MATRIX.md. Core incident, trace, approval and benchmark screens; Groq live path; reproducible Docker Compose; durable state; testable simulations. Out of scope: external production control, arbitrary shell, billing, customer SSO, training models and internet browsing agents.
## Success criteria
The full live path produces evidence-linked report, authenticated approval, exactly-once simulated effect, persisted recovery and real timings. Security denies unauthorized mutations independent of the model. Matched tests compare collection latency without hiding quality regressions. No numeric latency target without a measured baseline. Release requires all acceptance criteria, not just source presence.
