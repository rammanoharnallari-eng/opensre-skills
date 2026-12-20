# Installation

OpenSRE skills are plain `SKILL.md` folders. Install them wherever your agent host loads skills from.

## Requirements

- An agent host that supports skills (Claude Code, Claude apps with skills, the Claude Agent SDK, or any host that reads `SKILL.md` frontmatter).
- For validation and grading only: Python 3.10+ and PyYAML (`pip install -r requirements-dev.txt`).

## Claude Code

Personal install (all projects):

```bash
./scripts/install.sh                 # copies every skill to ~/.claude/skills/
./scripts/install.sh --group security   # only the eight security skills
```

```powershell
.\scripts\install.ps1                      # copies every skill to $HOME\.claude\skills\
.\scripts\install.ps1 -Group security
```

Project install (shared with the team through the repository):

```bash
./scripts/install.sh --target /path/to/project/.claude/skills
```

The installer copies, it does not symlink, so updating the library does not change installed skills until you re-run it. It refuses to overwrite a skill folder that differs from the library unless you pass `--force` / `-Force`.

Check the install by asking Claude Code: *"What skills do you have for syslog?"* — it should name `syslog-agent-operations`.

## Claude apps

Zip one skill folder (for example `skills/cloud-security-iam-review`) and upload it in the app's skills settings. Upload each skill you need; the safety framework link inside each skill points to `docs/SAFETY_FRAMEWORK.md`, so the key rules are also restated in each skill's *Safety contract* and *Prohibited actions* sections.

## Agent SDK and other hosts

Point the host's skills directory at `skills/`, or copy the folders you need. The frontmatter has only `name` and `description`, the most widely supported fields.

## Recommended agent permissions

Skills are designed for read-only access. Give the agent:

- read-only cloud credentials (for AWS, the `ReadOnlyAccess` or `SecurityAudit` managed policies, or narrower),
- read-only Kubernetes RBAC (`view`, without Secret read),
- shell access only on non-production hosts, or none,
- no access to secret values.

Keep your host's permission prompts on for commands that change state.

## Upgrading from 1.x

2.0 adds eight skills and does not change the names of the ten 1.x skills. Re-run the installer with `--force` / `-Force` to update existing skills. See [CHANGELOG.md](../CHANGELOG.md).

## Uninstall

Delete the skill folders from your skills directory, for example `~/.claude/skills/syslog-agent-operations`.
