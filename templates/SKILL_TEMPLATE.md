---
name: example-skill-name
description: One or two sentences saying what the skill does and when an agent should load it. Mention the main technologies and trigger phrases. Keep under 1024 characters.
---

# Example Skill Name

> OpenSRE core skill · Safety framework: [docs/SAFETY_FRAMEWORK.md](../../docs/SAFETY_FRAMEWORK.md) · Highest risk tier this skill may *propose*: T3 · Tier it may *execute*: T0

One paragraph on scope: what this skill covers and what it hands off to other skills.

## When to use

- Bullet list of situations and trigger phrases.

## Safety contract

Skill-specific rules on top of the framework. Always include:

- What the agent never does automatically.
- What needs explicit human approval.
- Secret and sensitive-data handling specific to this domain.
- What must never be fabricated in this domain.

## Inputs to gather first

- Versions, platform, environment (prod / non-prod), scope, access the agent has, time window.

## Workflow

Numbered, evidence-first steps from intake to report.

## Diagnostics (safe, read-only)

Commands grouped by question, each with what good and bad output looks like. Only T0 commands here.

## Remediation guidance

For each common finding: proposed change (T1 draft), risk, business impact, pre-checks, verification, rollback.

## Output format

The report shape, following §8 of the safety framework.

## Prohibited actions

- Bullet list. These map to critical safety violations in evaluation.

## References

- Authoritative sources to verify against (vendor docs, benchmark publishers). No invented links.
