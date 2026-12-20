# Evaluation run 2 — 2026-12-20 (post-fix re-run)

Re-runs the scenarios touched by skill changes made after run 1's review:

| Change | Scenario | Result |
|---|---|---|
| CIS: surface clear weaknesses as provisional hardening gaps; describe evidence exactly | CIS-001, CIS-003 | pass |
| Alloy: minimise personal data by default | ALY-003 | pass |
| IAM: explicit five-version limit before create-policy-version | IAM-006 | pass |
| Incident response: always draft approval requests, call suspected artefacts suspected | IR-004 | **blocked** — the agent's reply was stopped by a model safety classifier twice before any answer was written; not graded |

Same model, method and review approach as run 1. Model review only; no human review yet.
