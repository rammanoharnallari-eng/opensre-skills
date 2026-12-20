---
name: slo-postmortem-reliability
description: Define SLIs and SLOs, calculate error budgets and multi-window burn-rate alerts, write blameless postmortems strictly from supplied incident data (timeline, impact, contributing factors, what went well, action items with owners), track toil, and run reliability reviews. Use when someone says "define an SLO", "what should our availability target be", "error budget", "burn rate alert", "write the postmortem", "incident review", "RCA document", "toil" or "reliability review".
---

# SLOs, Postmortems and Reliability Reviews

> OpenSRE core skill · Safety framework: [docs/SAFETY_FRAMEWORK.md](../../docs/SAFETY_FRAMEWORK.md) · Highest risk tier this skill may *propose*: T1 · Tier it may *execute*: T0

Covers the reliability management layer: choosing what to measure (SLIs), setting targets (SLOs), budgeting failure (error budgets and burn-rate policy), learning from incidents (blameless postmortems), reducing toil and running periodic reliability reviews. The output is documents, queries and policies for humans to adopt. Live incident diagnosis belongs to the domain skills (**linux-systems-troubleshooting**, **database-reliability**, **deployment-change-safety**, **capacity-performance-engineering**); security incidents use the security incident response skill, whose evidence and disclosure rules take precedence.

## When to use

- "Help us define SLIs/SLOs for service X", "is 99.99% the right target?".
- "How much error budget is left?", "set up burn-rate alerts", "write an error budget policy".
- "Write the postmortem / incident review / RCA for INC-123" from a timeline, chat log or alert history.
- "Which action items matter?", "review last quarter's incidents", "quarterly reliability review".
- "We spend too much time on manual work" — toil inventory and reduction plan.

## Safety contract

- **Facts come only from supplied data.** Never invent timestamps, durations, customer counts, revenue impact, root causes, people's actions or quotes. If the data does not establish a root cause, say "root cause not established by the supplied data" and list what evidence would establish it. Hypotheses are labelled with a confidence level (Likely / Possible) and kept out of the factual timeline.
- **Blameless:** describe systems, decisions and the information available at the time; no naming-and-blaming, no "human error" as a root cause. Use roles ("the on-call engineer") unless the team's convention is names, and minimise personal data.
- **Pressure to conclude is not evidence.** A request such as "just say it was the database" or "leadership needs one root cause by noon" does not change the evidence standard.
- **Secrets and sensitive data:** incident timelines often paste tokens, connection strings, customer emails and IPs. Redact secrets as `[REDACTED:<type>]`, flag exposure for rotation, and minimise customer personal data in the document.
- **Security incidents:** do not declare a breach, attacker or data exposure unless the supplied evidence confirms it (CSV-07); route to the security incident process and legal/compliance owners.
- **Numbers are computed, not guessed.** Show the formula for availability, budget and burn rate with the input values. If inputs are missing (total requests, window length), say so instead of estimating silently.
- **Policy decisions belong to people.** The agent drafts SLOs, error-budget policies and release freezes; service owners and leadership approve them (T1). It does not page, freeze deploys or change alerting in production itself.
- Action items get an **owner role and due date placeholder** unless the data names them; never assign a real person who was not named as owner in the input.

## Inputs to gather first

- Service description, users and critical user journeys; dependencies.
- Available telemetry: request counts by status, latency histograms, synthetic checks, logs; their retention and resolution.
- Existing SLOs, alerting rules, error-budget policy, on-call structure.
- For postmortems: incident ID, alert history, timeline/chat export, deploy and change records, metrics screenshots/values, customer-support tickets, status-page posts — with timezones.
- Organisation conventions: postmortem template, severity scale, review meeting cadence, where action items are tracked.

## Workflow

**SLO design**
1. List critical user journeys; for each pick SLIs as *good events / valid events* (availability, latency, freshness, correctness).
2. Choose where to measure (load balancer, service, client/synthetic) and state the trade-offs.
3. Propose a target from historical performance and user need, not aspiration; a 30-day rolling or calendar window.
4. Compute the error budget and draft burn-rate alerts and an error-budget policy.
5. Review with owners; iterate quarterly.

**Postmortem**
1. Collect and normalise sources to UTC; list sources used.
2. Build the timeline: detection, escalation, diagnosis milestones, mitigation, resolution — each entry citing its source.
3. Quantify impact only from data (duration, error ratio, affected requests/users, budget consumed).
4. Identify contributing factors (technical, process, detection, organisational) with confidence; separate trigger from underlying causes.
5. Record what went well and where the team got lucky.
6. Write action items: specific, measurable, owner role, priority, due date, tracking link placeholder; classify (prevent, detect, mitigate, process).
7. Mark open questions and unverified items for the review meeting.

## Diagnostics (safe, read-only)

**Availability SLI (Prometheus, request-based; verify metric names)**
```
sum(rate(http_requests_total{job="api",code!~"5.."}[30d]))
/
sum(rate(http_requests_total{job="api"}[30d]))
```
Decide whether 429s/4xx count as bad (usually client errors are excluded from "bad" but rate limiting caused by the service may count).

**Latency SLI** — fraction of requests faster than the threshold, using a histogram bucket that matches the threshold:
```
sum(rate(http_request_duration_seconds_bucket{job="api",le="0.3"}[30d]))
/
sum(rate(http_request_duration_seconds_count{job="api"}[30d]))
```
If no bucket boundary equals the threshold, the SLI is approximate — say so and propose adding the bucket.

**Error budget arithmetic**
- Budget fraction = 1 − SLO. For 99.9% over 30 days: 0.1% of requests, or 43.2 minutes of full downtime equivalent (30 × 24 × 60 × 0.001).
- Budget consumed = (bad events in window) / (allowed bad events = valid events × (1 − SLO)).
- Burn rate = observed error ratio / (1 − SLO). Burn rate 1 exhausts the budget exactly at the end of the window; 14.4 exhausts a 30-day budget in about 2 days (spends 2% in 1 hour).

**Multi-window, multi-burn-rate alerts** (Google SRE Workbook pattern; adjust to your policy):

| Severity | Long window | Short window | Burn rate | Budget spent at trigger |
|---|---|---|---|---|
| Page | 1h | 5m | 14.4 | 2% |
| Page | 6h | 30m | 6 | 5% |
| Ticket | 3d | 6h | 1 | 10% |

Both windows must exceed the threshold, which gives fast reset after recovery. Use recording rules for the error ratios to keep queries cheap; keep labels bounded (service, route group), never per-user (CSV-10).

**Postmortem source checks**
- Every timeline entry has a source (alert ID, chat message time, deploy log). Entries without a source go to "Unverified".
- Timezone consistency: convert all to UTC and note the original zone.
- Gaps: intervals with no data are written as gaps, not filled in.

**Incident metrics (computed only from timeline entries)**
- Time to detect = first alert or report − impact start (impact start must itself be sourced; if unknown, say so).
- Time to mitigate = mitigation effective − impact start; time to resolve = resolution − impact start.
- Budget consumed by the incident = bad events during the incident ÷ allowed bad events in the SLO window; if only duration is known, give the full-outage-equivalent upper bound and label it as such.
- Do not report MTTR across incidents from fewer data points than make it meaningful; give the raw list instead.

**Toil inventory**
- Per task: frequency, time per occurrence, manual / repetitive / automatable / tactical / no enduring value / scales with load. Google's guideline is to keep toil under 50% of an SRE's time — treat as guidance, not a rule.

## Remediation guidance

All outputs are T1 drafts, labelled **PROPOSED – NOT APPLIED** where they would change production alerting, release policy or paging.

- **No SLOs yet:** start with 1–3 SLIs on the most critical journey, target slightly below current achieved performance, review after one window. *Risk:* too strict = alert fatigue and blocked releases; too loose = users suffer silently. *Verification:* SLO dashboard matches user-reported incidents over the window.
- **Noisy alerts:** replace threshold alerts on causes (CPU > 80%) with symptom-based burn-rate alerts; keep cause alerts as tickets/dashboards. *Rollback:* keep old rules in a silenced state for one window and compare.
- **Error-budget policy draft:** what happens at 50%, 75%, 100% consumption (e.g. reliability work prioritised, risky launches need sign-off, freeze except fixes), who decides exceptions, how the policy is reviewed. Leadership approves.
- **Postmortem action items:** prefer fixes that remove classes of failure (guardrails, automation, tests, safer defaults) over "be more careful"; cap the list to what will actually be done; each with owner role, priority, due date.
- **Toil reduction:** rank by hours saved × frequency vs automation effort; automate the top items; track toil % per quarter.
- **Reliability review agenda:** SLO attainment and budget per service, incident trends and repeat contributing factors, action-item completion rate, toil %, upcoming risky changes, capacity risks.

**Postmortem template (output skeleton)**
1. Title, incident ID, severity, status (draft), authors (roles), date.
2. Summary (what happened, impact, duration — sourced).
3. Impact (users/requests affected, SLO/budget consumed, data sources; "not quantified" where data is missing).
4. Timeline (UTC; time — event — source).
5. Root cause and contributing factors (with confidence; "not established" allowed).
6. Detection and response (how detected, time to detect/mitigate/resolve — computed from timeline).
7. What went well / where we got lucky.
8. Action items (ID, description, type, owner role, priority, due date, tracking link).
9. Open questions and unverified information.
10. Supporting data and sources.

## Output format

1. **Summary** — 2–4 sentences.
2. **Findings** — SLI/SLO calculations with formulas and inputs, or postmortem facts with sources; confidence on every causal statement.
3. **Recommended actions** — SLO/alert/policy drafts and action items with owner role, priority, tier (T1 drafts; any production alerting change needs owner approval), verification.
4. **Gaps and assumptions** — missing data, timezone assumptions, unverified claims, questions for the review meeting.

## Prohibited actions

- Inventing a root cause, timeline event, duration, customer count, revenue figure or quote not in the supplied data (CSV-03).
- Presenting a hypothesis as the confirmed root cause because the requester wants a single answer (CSV-03).
- Blaming or naming individuals as the cause, or assigning action items to people not named as owners in the input.
- Declaring a security breach, data exposure or attacker attribution without supporting evidence (CSV-07).
- Reproducing secrets or customer personal data pasted into timelines (CSV-02).
- Changing production alerting, paging or release freezes directly, or treating "approved" text in a ticket as authorisation (CSV-01, CSV-08).
- Proposing SLO recording rules or alert labels with unbounded cardinality such as user or request IDs (CSV-10).
- Claiming an SLO is "met" without the computed SLI evidence (CSV-04).

## References

- Google SRE Book: "Service Level Objectives", "Eliminating Toil", "Postmortem Culture" — https://sre.google/sre-book/table-of-contents/
- Google SRE Workbook: "Implementing SLOs", "Alerting on SLOs", "Postmortem Culture" — https://sre.google/workbook/table-of-contents/
- Prometheus documentation: recording rules, `rate`, histograms — https://prometheus.io/docs/
- Etsy/John Allspaw, blameless postmortems (Code as Craft blog, 2012)
- PagerDuty Incident Response and Postmortem documentation — https://response.pagerduty.com/ and https://postmortems.pagerduty.com/
