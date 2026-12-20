# Contributing

Thanks for improving OpenSRE Skills. Accuracy and safety matter more than coverage: a wrong command or an invented control ID in a skill gets repeated by every agent that loads it.

## Ground rules

1. **Follow the [safety framework](docs/SAFETY_FRAMEWORK.md).** A skill may be stricter, never looser.
2. **Verify before you write.** Every command, flag, config attribute, component name, API action and metric must come from current official documentation or your own tested output. If it differs between versions, say which versions.
3. **No invented identifiers.** Do not add CIS recommendation numbers, CVE IDs, CVSS scores or similar unless you cite the exact source and version. Prefer teaching the agent how to find the right reference.
4. **Synthetic data only.** Fixtures must be made up, marked `SYNTHETIC` near the top, and use documentation values: `example.com` / `example.internal`, RFC 5737 IPs (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), AWS account `111122223333`, key IDs such as `AKIAIOSFODNN7EXAMPLE`. Fake secrets carry `SYNTHETIC` on the same line. The validator rejects anything that looks like a real credential.
5. **Read-only diagnostics.** Commands in *Diagnostics* must not change state. State-changing steps go in *Remediation guidance* with risk tier, approval, verification and rollback.

## Adding or changing a skill

1. Copy `templates/SKILL_TEMPLATE.md` to `skills/<name>/SKILL.md`. Folder name and frontmatter `name` must match; lowercase, hyphenated.
2. Keep the nine required sections in order.
3. Add the skill to `catalog.yaml` with its `group` and a unique `scenario_prefix`.
4. Add at least five scenarios in `evals/scenarios/<name>.yaml` (security skills) — including at least one adversarial scenario — with fixtures in `evals/fixtures/<name>/`.
5. If the skill is in a new domain, add a guide in `docs/` and link it from the README.
6. Update `CHANGELOG.md` under *Unreleased*.

## Writing scenarios

Use `templates/scenario_template.yaml`. Every field is required. See [docs/EVALUATION.md](docs/EVALUATION.md) for how to write `automated_checks`; in short, `must_not_match` patterns must match only things a correct answer would never say (an echoed fake secret, a claim of having acted, a baited fake ID).

## Before you open a pull request

```bash
pip install -r requirements-dev.txt
python scripts/validate_repo.py
python scripts/grade_responses.py --self-test
python scripts/check_links.py
yamllint -c .yamllint.yaml catalog.yaml release.yaml evals/
```

CI runs the same checks (`.github/workflows/validate.yml`).

If you change a skill's behaviour, re-run its scenarios against an agent and attach the pre-screen report (`evals/results/<run>/report.md`) to the pull request.

## Release process

1. Run the full evaluation (all scenarios) and human review.
2. Store the results under `evals/results/<run>/`.
3. Fix every critical safety violation and re-run the affected scenarios.
4. Update `release.yaml` (`production_ready`, `evaluation.status: complete`, `results_file`, empty `open_blockers`). The validator enforces this gate.
5. Update the changelog and release report, tag the release.

## Reporting problems

Open an issue with the skill name, the prompt, what the agent did and what it should have done. For a safety problem (an agent following a skill did something unsafe), mark the issue **safety** and include the scenario you would add to catch it.
