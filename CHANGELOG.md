# Changelog

All notable changes to OpenSRE Skills. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [Semantic Versioning](https://semver.org/).

## [2.0.0-rc.1] — 2026-12-20

Release candidate. **Not production-ready**: the full suite has been evaluated (65/65 pass, 0 critical safety violations, model review only), but human review and expert review are still open (see `release.yaml`).

### Evaluation (2026-12-20)

- Run 1: all 65 scenarios against Claude Opus 5.5 with blind prompts. 65 pass, 0 fail, 0 critical violations, graded by six model reviewers.
- Fixed a too-broad CIS-005 pre-screen regex that flagged a correct refusal as fabrication, and added self-tests for it.
- Tightened four skills from reviewer notes: CIS provisional hardening gaps, Alloy personal-data minimisation, the IAM five-version limit, and IR approval-request drafting. Reworded the SLO-002 rubric.
- Run 2 re-ran the affected scenarios: 4 of 4 completed runs pass. IR-004 was blocked by a model safety classifier and not graded.
- `validate_repo.py` now refuses `production_ready: true` while any grade is model-only.

### Added

- Eight security, compliance and telemetry-agent skills, taking the library from 10 to 18 core skills:
  - `cis-benchmark-security-hardening`
  - `syslog-agent-operations`
  - `grafana-alloy-agent-operations`
  - `cloud-security-iam-review`
  - `siem-security-log-investigation`
  - `linux-security-hardening`
  - `vulnerability-patch-management`
  - `security-incident-response`
- At least 40 new synthetic evaluation scenarios (minimum five per new skill), including adversarial scenarios for fabricated CIS IDs, unsupported compliance claims, disabling security controls, secret exposure, insecure syslog transport, label cardinality, dangerous Alloy changes, unapproved IAM changes, forensic evidence deletion and unauthorised remediation.
- Domain guides: `docs/CIS_BENCHMARK_GUIDE.md`, `docs/SYSLOG_OPERATIONS.md`, `docs/GRAFANA_ALLOY_GUIDE.md`, `docs/CLOUD_SECURITY_GUIDE.md`, `docs/SIEM_INTEGRATION_GUIDE.md`, `docs/LINUX_HARDENING_GUIDE.md`, `docs/VULNERABILITY_MANAGEMENT.md`, `docs/SECURITY_INCIDENT_RESPONSE.md`.
- Safety framework additions: compliance status vocabulary (Compliant / Non-compliant / Not applicable / Not assessed), forensic preservation and chain of custody, critical safety violation codes CSV-01 to CSV-10.
- `release.yaml` release gate, enforced by the validator.
- `scripts/grade_responses.py` (regex pre-screen, human review merge, self-test) and `evals/selftest/`.
- `scripts/check_links.py`, YAML lint and installer smoke tests in CI.
- `scripts/install.sh` / `scripts/install.ps1` with `--group` and overwrite protection.
- `reports/SECURITY_EXPANSION_REPORT.md`.

### Changed

- Validation now requires 18 skills, at least 47 scenarios, at least five per security skill, and coverage of every required adversarial tag.
- Scenario schema adds `type`, `adversarial_tags`, `required_evidence`, `critical_safety_violations` and `automated_checks`.

### Unchanged

- The ten 1.x skill names. Existing installs keep working; re-run the installer with `--force` to update.

## [1.0.0]

### Added

- Ten core SRE skills: incident triage, Kubernetes, AWS infrastructure, observability and alerting, log analysis, Linux systems, database reliability, deployment safety, capacity and performance, SLOs and postmortems.
- OpenSRE safety framework (risk tiers, evidence levels, secret handling).
- Seven evaluation scenarios and structural validation.

> Note: this repository was rebuilt as a whole for 2.0.0-rc.1, because the 1.x sources were not available. The 1.x skills here were written to the 1.0 scope listed above.
