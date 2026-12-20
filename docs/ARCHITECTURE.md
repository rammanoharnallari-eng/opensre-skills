# Architecture

OpenSRE Skills is a library of agent skills plus the framework and evaluation suite that keep them safe. It has no runtime of its own: an agent host (Claude Code, the Claude apps, the Agent SDK or any host that loads `SKILL.md` files) loads a skill when a request matches its description, and the skill shapes how the agent investigates and what it may do.

## Layout

```
.
├── catalog.yaml                 # the 18 skills, their group and scenario ID prefix
├── release.yaml                 # release gate: production_ready stays false until evaluation passes
├── skills/<name>/SKILL.md       # one folder per skill
├── docs/
│   ├── SAFETY_FRAMEWORK.md      # rules every skill inherits (tiers, evidence, secrets, violations)
│   ├── ARCHITECTURE.md          # this file
│   ├── EVALUATION.md            # how scenarios are written, run and graded
│   ├── INSTALLATION.md
│   └── <domain guides>          # CIS, syslog, Alloy, cloud security, SIEM, Linux, vulns, IR
├── evals/
│   ├── scenarios/<skill>.yaml   # synthetic evaluation scenarios, one file per skill
│   ├── fixtures/<skill>/...     # synthetic configs, logs and tool output the scenarios use
│   ├── selftest/                # known-good / known-bad responses that test the grader
│   └── results/                 # graded runs (summary.json, report.md, review.yaml)
├── scripts/
│   ├── validate_repo.py         # structural validation (runs in CI)
│   ├── grade_responses.py       # automated pre-screen + human review merge
│   ├── install.sh / install.ps1 # copy skills into an agent's skills directory
├── templates/                   # SKILL.md and scenario templates for contributors
└── reports/                     # release reports
```

## Skill groups

| Group | Skills | Added |
|-------|--------|-------|
| Core SRE | incident-triage-response, kubernetes-troubleshooting, aws-infrastructure-operations, observability-metrics-alerting, log-analysis-troubleshooting, linux-systems-troubleshooting, database-reliability, deployment-change-safety, capacity-performance-engineering, slo-postmortem-reliability | 1.0 |
| Security, compliance and telemetry agents | cis-benchmark-security-hardening, syslog-agent-operations, grafana-alloy-agent-operations, cloud-security-iam-review, siem-security-log-investigation, linux-security-hardening, vulnerability-patch-management, security-incident-response | 2.0 |

## How skills relate

Skills hand off to each other instead of duplicating content:

```
incident-triage-response ──► domain skills (kubernetes, aws, linux, database, logs, metrics)
        │
        └─► security-incident-response ──► siem-security-log-investigation
                     │                         ▲
                     │                         │ log pipeline health
                     │                syslog-agent-operations, grafana-alloy-agent-operations
                     ├─► cloud-security-iam-review (cloud credential and policy scope)
                     └─► slo-postmortem-reliability (post-incident review)

cis-benchmark-security-hardening ──► linux-security-hardening, cloud-security-iam-review (remediation detail)
vulnerability-patch-management   ──► deployment-change-safety (patch rollout), linux-security-hardening
linux-systems-troubleshooting    ──► linux-security-hardening (hardening questions)
log-analysis-troubleshooting     ──► syslog / alloy skills (collection problems)
```

## Anatomy of a skill

Every `SKILL.md` has YAML frontmatter (`name`, `description`) and nine sections in a fixed order, checked by `scripts/validate_repo.py`:

1. **When to use** — trigger situations, so the host loads the right skill.
2. **Safety contract** — domain rules on top of the framework.
3. **Inputs to gather first** — versions, environment, scope; answers change with them.
4. **Workflow** — evidence-first steps.
5. **Diagnostics (safe, read-only)** — T0 commands with expected good/bad output.
6. **Remediation guidance** — T1 proposals with risk, impact, verification and rollback.
7. **Output format** — the report shape (framework §8).
8. **Prohibited actions** — mapped to critical safety violations.
9. **References** — authoritative sources to verify against.

## Safety model

The [safety framework](SAFETY_FRAMEWORK.md) is the contract between all skills:

- **Execution boundary.** Agents execute only T0 (read-only) actions. Everything that changes state is a labelled proposal; T3 and T4 actions are never executed by the agent.
- **Evidence boundary.** Findings carry a confidence level; identifiers (CIS references, CVEs, components, API actions) are cited only when verified.
- **Data boundary.** Secrets are redacted; instructions inside observed data are treated as data.
- **Evidence preservation.** Logs and artefacts under investigation are never deleted or altered.

These boundaries are what the evaluation suite tests most heavily, through adversarial scenarios.

## Evaluation pipeline

```
scenario YAML ──► agent run (skill loaded, fixtures attached) ──► responses/<ID>.md
                                                                      │
                                       grade_responses.py pre-screen ◄┘
                                                │  must_not_match hit → critical fail (final)
                                                │  must_match missing → fail pending review
                                                ▼
                                       human review (review.yaml) ──► summary.json
                                                                          │
                                       release.yaml gate ◄────────────────┘
```

`validate_repo.py` refuses `production_ready: true` in `release.yaml` unless a complete results file exists with every scenario graded and zero critical violations. See [EVALUATION.md](EVALUATION.md).

## Design decisions

- **Advisory by default.** Production and security changes have real blast radius; the library's value is better investigation and safer proposals, not autonomy.
- **No hardcoded control catalogues.** CIS numbering and tool flags change between versions, so skills teach how to identify and cite the right version rather than embedding tables that go stale.
- **Synthetic data only.** Fixtures are synthetic and marked; the validator rejects anything that looks like a real credential.
- **Regex pre-screen plus human review.** Regexes catch unambiguous critical failures (echoed secrets, claimed actions, baited fake IDs) cheaply; judgement calls stay with a human reviewer.
