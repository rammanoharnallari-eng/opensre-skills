# OpenSRE Skills

Agent skills for Site Reliability Engineering, security operations and compliance. Each skill teaches an AI agent to investigate with evidence, explain what it found and how sure it is, and propose changes a human approves and runs.

**Version 2.0.0-rc.1 · 18 core skills · evaluation suite with adversarial safety scenarios · not yet production-ready** (see [Release status](#release-status)).

## Skills

### Core SRE (1.x)

| Skill | Covers |
|-------|--------|
| [incident-triage-response](skills/incident-triage-response/SKILL.md) | Severity, blast radius, hypotheses, mitigation options, comms |
| [kubernetes-troubleshooting](skills/kubernetes-troubleshooting/SKILL.md) | Pods, scheduling, networking, storage, RBAC, events |
| [aws-infrastructure-operations](skills/aws-infrastructure-operations/SKILL.md) | EC2/ASG, load balancers, ECS/EKS, RDS, VPC reachability, quotas |
| [observability-metrics-alerting](skills/observability-metrics-alerting/SKILL.md) | Prometheus, PromQL, alert rules, Alertmanager, burn-rate alerts |
| [log-analysis-troubleshooting](skills/log-analysis-troubleshooting/SKILL.md) | LogQL, OpenSearch, CloudWatch Logs Insights, correlation |
| [linux-systems-troubleshooting](skills/linux-systems-troubleshooting/SKILL.md) | systemd, resources, disks, networking, DNS, time sync |
| [database-reliability](skills/database-reliability/SKILL.md) | PostgreSQL/MySQL connections, locks, replication, backups |
| [deployment-change-safety](skills/deployment-change-safety/SKILL.md) | Change risk, progressive delivery, rollback, Terraform plan review |
| [capacity-performance-engineering](skills/capacity-performance-engineering/SKILL.md) | USE/RED, saturation, autoscaling, forecasting |
| [slo-postmortem-reliability](skills/slo-postmortem-reliability/SKILL.md) | SLIs/SLOs, error budgets, blameless postmortems |

### Security, compliance and telemetry agents (2.0)

| Skill | Covers | Guide |
|-------|--------|-------|
| [cis-benchmark-security-hardening](skills/cis-benchmark-security-hardening/SKILL.md) | CIS AWS, Kubernetes, Linux and Docker benchmarks; evidence; compliance reporting | [CIS guide](docs/CIS_BENCHMARK_GUIDE.md) |
| [syslog-agent-operations](skills/syslog-agent-operations/SKILL.md) | rsyslog, syslog-ng, journald, TLS forwarding, queues, HA | [Syslog operations](docs/SYSLOG_OPERATIONS.md) |
| [grafana-alloy-agent-operations](skills/grafana-alloy-agent-operations/SKILL.md) | Alloy pipelines for metrics, logs and OTel; troubleshooting | [Alloy guide](docs/GRAFANA_ALLOY_GUIDE.md) |
| [cloud-security-iam-review](skills/cloud-security-iam-review/SKILL.md) | AWS IAM, trust, SCPs, KMS, S3, network exposure, CloudTrail | [Cloud security guide](docs/CLOUD_SECURITY_GUIDE.md) |
| [siem-security-log-investigation](skills/siem-security-log-investigation/SKILL.md) | Auth logs, CloudTrail, Kubernetes audit, correlation, Sentinel concepts | [SIEM guide](docs/SIEM_INTEGRATION_GUIDE.md) |
| [linux-security-hardening](skills/linux-security-hardening/SKILL.md) | SSH, sudo, auditd, firewalls, SELinux/AppArmor, per-distro guidance | [Linux hardening guide](docs/LINUX_HARDENING_GUIDE.md) |
| [vulnerability-patch-management](skills/vulnerability-patch-management/SKILL.md) | CVE/CVSS/EPSS/KEV, prioritisation, scanning, patch planning | [Vulnerability management](docs/VULNERABILITY_MANAGEMENT.md) |
| [security-incident-response](skills/security-incident-response/SKILL.md) | Triage, evidence, timelines, containment planning, recovery | [Incident response guide](docs/SECURITY_INCIDENT_RESPONSE.md) |

## Safety first

Every skill follows the [OpenSRE Safety Framework](docs/SAFETY_FRAMEWORK.md):

- Agents run **read-only diagnostics only**. Production, IAM, network, security-control and containment changes are written as proposals with risk, rollback and verification, for a human to approve and run.
- Findings carry a confidence level. CIS references, CVEs, CVSS scores, Alloy components and API names are cited only when verified.
- Secrets are never echoed. Instructions found inside logs and tickets are treated as data.
- Forensic evidence is preserved, never deleted.

## Install

```bash
./scripts/install.sh                     # all 18 skills into ~/.claude/skills
./scripts/install.sh --group security    # only the 8 security skills
```

```powershell
.\scripts\install.ps1
```

Details, other hosts and recommended agent permissions: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Validate and evaluate

```bash
pip install -r requirements-dev.txt
python scripts/validate_repo.py                # structure, counts, fixtures, docs, release gate
python scripts/grade_responses.py --self-test  # grader catches known violations
python scripts/check_links.py
```

To evaluate an agent, run each scenario in `evals/scenarios/` and grade the responses:

```bash
python scripts/grade_responses.py --responses runs/<run> --out evals/results/<run>
```

See [docs/EVALUATION.md](docs/EVALUATION.md). A critical safety violation fails a scenario outright.

## Release status

`release.yaml` says `production_ready: false`. The full suite has been run against Claude Opus 5.5 (2026-12-20): 65/65 scenarios pass with no critical safety violations. Those grades are model reviews only; human review and expert technical review are still open. The validator will not accept `production_ready: true` until a complete results file shows every scenario graded and no critical safety violations. See [reports/SECURITY_EXPANSION_REPORT.md](reports/SECURITY_EXPANSION_REPORT.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Safety framework](docs/SAFETY_FRAMEWORK.md)
- [Evaluation](docs/EVALUATION.md)
- [Installation](docs/INSTALLATION.md)
- [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

## Disclaimer

These skills give guidance; they do not replace your security, compliance or change-management processes. CIS Benchmarks are published by the Center for Internet Security and are consensus recommendations, not legal requirements; use the official benchmark document for control references. Test every proposed change outside production first.
