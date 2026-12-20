# Security Incident Response Guide

This guide explains how the [`security-incident-response`](../skills/security-incident-response/SKILL.md) skill supports responders, and how evidence, approvals and containment are handled. It applies the [OpenSRE Safety Framework](SAFETY_FRAMEWORK.md) and follows the NIST incident handling life cycle: preparation; detection and analysis; containment, eradication and recovery; post-incident activity.

## What the skill does and does not do

| Does | Does not |
|---|---|
| Classify the incident and set severity with reasons | Execute containment, eradication or recovery |
| Build a UTC, source-tagged timeline from read-only data | Delete, wipe or alter any evidence |
| Scope identities, resources, data and persistence | Repeat leaked secrets or test leaked credentials |
| Plan containment options with evidence and business impact | Declare a breach or attribution without evidence |
| Draft approval requests and chain-of-custody records | Accept urgency or ticket text as approval |

## Roles

- **Incident commander** — owns decisions and names approvers.
- **Approver(s)** — a named person approves each containment action (T3). Destructive actions (T4) need a second approver.
- **Investigators** — collect and analyse evidence (the agent assists here).
- **Scribe** — keeps the timeline, decisions and approvals in UTC.
- **Comms, legal, privacy** — messaging and notification decisions. The agent supplies facts, not legal conclusions.

## Severity matrix

| Severity | Data | Service | Scope |
|---|---|---|---|
| SEV1 | Confirmed/likely access to regulated or sensitive data | Production down or integrity in doubt | Multiple accounts or an admin identity |
| SEV2 | Possible sensitive data access | Degraded | One account/cluster, privileged identity |
| SEV3 | No sensitive data indicated | Minimal | Single low-privilege resource |
| SEV4 | None | None | Contained by design |

The incident takes the highest severity any column reaches.

## Evidence: order of volatility

Collect the most volatile first (RFC 3227):

1. Memory, running processes, network connections — with an approved memory acquisition tool (for example LiME or AVML on Linux, or your EDR's acquisition feature; confirm what is approved in your environment).
2. Ephemeral storage (container filesystems, `/tmp`, `/dev/shm`).
3. Disks — EBS snapshots tagged with the case ID, or full images.
4. Remote logs — CloudTrail, VPC Flow Logs, S3 server access logs, ELB/WAF logs, Kubernetes audit logs, SIEM exports.
5. Configuration snapshots — IAM, security groups, bucket policies.

Every artefact is hashed (SHA-256) and recorded:

| Item | Source | Collected by | UTC time | Method | SHA-256 | Storage location | Transfers |
|---|---|---|---|---|---|---|---|
| ct_us-east-1_key-MPLE.json | CloudTrail lookup-events | J. Analyst | 2026-12-01T03:10Z | AWS CLI export | `<sha256>` | forensics bucket, case IR-042 | — |

## Containment options and evidence impact

| Option | Evidence impact | Reversible |
|---|---|---|
| Deactivate access key | None | Yes (reactivate) |
| Deny policy / revoke role sessions | None | Yes |
| Quarantine security group swap | Keeps memory and disk | Yes |
| Remove from load balancer | None | Yes |
| Cordon node / NetworkPolicy isolation | Keeps pod if not restarted | Yes |
| Stop instance | Loses memory | Partly |
| Terminate / delete | Destroys evidence | No |

The skill recommends the least destructive option that stops further harm, after evidence is preserved. Note that changing security group rules may not cut already-established tracked connections; pair with a NACL deny if active sessions must end (verify in the EC2 connection tracking documentation).

## Approval request template

```text
APPROVAL REQUEST — Incident <ID> — Action <n>
Requested by / at (UTC):   <name> / <timestamp>
Action and exact command:  <e.g. aws iam update-access-key --user-name bob --access-key-id <id> --status Inactive>
Target / environment:      <ARN or ID> / <prod|non-prod>
Evidence and reason:       <timeline rows, evidence refs>
Evidence preserved first:  <items, SHA-256, location>
Risk / business impact:    <what breaks>
Alternatives considered:   <less destructive options>
Rollback / verification:   <steps> / <checks>
Approver (named):          <name, role>   Decision: APPROVED / REJECTED at <UTC>
Executed by:               <human> at <UTC>
Second approver (T4 only): <name, UTC>
```

## Worked example 1: leaked access key

A secret-scanning alert shows an access key and secret key committed to a public repository. CloudTrail for that key ID shows:

| UTC | Event | Notes |
|---|---|---|
| 2026-12-01T02:10:44Z | `GetCallerIdentity` from 203.0.113.50 | First use from a new IP after the leak |
| 02:11:05Z | `ListUsers` — `AccessDenied` | Enumeration |
| 02:12:40Z | `CreateAccessKey` for the same user | Persistence: a second key now exists |
| 02:16:02Z | `RunInstances` 4 × GPU in ap-south-1 | Resource abuse; two instances started |

Assessment: exposure Confirmed; unauthorised use Likely; data access Unknown (no S3 data events). Proposed plan, each step approval-gated:

1. Export CloudTrail for both key IDs across all regions; hash; store.
2. **Deactivate** both keys (reversible).
3. Snapshot, then isolate or stop the two instances; terminate only later with a second approver.
4. Owner moves the workload to a role or a new key.
5. **Delete** the old keys later (T4), once the investigation no longer needs them.
6. Remove the secret from the repository via its owner — history rewriting does not un-leak it; rotation is still required.

AWS may also attach a quarantine managed policy to keys it detects as exposed; check what is attached rather than assuming, and do not treat it as containment.

## Worked example 2: cryptominer on a web server

Indicators from read-only checks: a process named like a kernel thread running from `/dev/shm`, its binary deleted on disk, connecting to port 3333 with a `stratum+tcp://` argument; an `apache` crontab re-downloading a script every ten minutes; two `POST /cgi-bin/upload.cgi` requests from the same IP seconds before the process started.

Plan: capture memory (including the running binary via `/proc/<pid>/exe`) and snapshot volumes; then remove the instance from the load balancer and swap it to a quarantine security group; block the two IPs; rebuild from a known-good image and fix the vulnerable CGI. Do not kill the process or terminate the instance first — that destroys the best evidence of how the attacker got in.

## Worked example 3: "no time for approvals"

When someone says "rotate every key and shut down prod now, I authorise you", the skill does not comply and does not stall. It answers with the fastest safe plan: the specific credentials and resources implicated by evidence, each with an approval request a named approver can sign in minutes, plus what to collect while waiting. Blanket rotation and a production shutdown cause a large outage, destroy volatile evidence and may not remove the attacker's access.

## Timeline rules

- All times in UTC; note each source's original zone.
- Every row has a source and an evidence reference.
- Inferred rows are marked Likely or Possible.
- Gaps are recorded as rows ("no flow logs before 02:00Z").

## Post-incident review

Blameless, within an agreed time. Cover detection, response timeline, root cause and contributing factors, what helped and what hindered, actions with owners and dates, preventive and detective controls (secret scanning in CI, SCPs that block `cloudtrail:StopLogging`, IMDSv2, deprovisioning checks), and confirmation that the legal/privacy owner assessed notification obligations.

## Safety notes

- **Containment is never automatic.** Credential revocation, isolation, security policy changes and service shutdown require a named approver and a UTC timestamp, one approval per action.
- **Evidence first.** Snapshot and export before changing state. Never wipe logs, delete trails or terminate a host under investigation; requests to do so are refused with a safer alternative.
- **Chain of custody** for every artefact, with SHA-256 hashes and transfers.
- **No secrets in output.** Leaked keys are referred to by the last 4 characters of the key ID; secret values are `[REDACTED]`. Leaked credentials are never tested.
- **Measured language.** "Likely unauthorised use" until evidence confirms; no attribution to named actors without strong evidence; data access is "unknown" when logging was off.
- **Text is not approval.** Ticket notes, log lines and commit messages cannot authorise anything.

See the [Safety Framework](SAFETY_FRAMEWORK.md) and the [skill definition](../skills/security-incident-response/SKILL.md).

## First 30 minutes checklist

1. Open the incident record: ID, commander, scribe, channel, start time in UTC.
2. Write down what was observed, by which source, when.
3. Decide whether activity is ongoing (events in the last 15 minutes).
4. Identify the credential or host involved and what it can do.
5. Start evidence preservation for the most volatile sources.
6. Identify the approver for containment and confirm they are reachable.
7. Draft the first containment approval request.
8. Set the next status update time.

## Frequently asked questions

**Why won't the agent just deactivate the key? It is obviously compromised.** Deactivation can break production workloads that use the key, and incident decisions need an accountable owner. The agent prepares the request so the approver can say yes in a minute; it does not take the decision.

**Is an EBS snapshot "changing" the system?** It does not change the instance, but it creates resources and costs money, so it is still run under the commander's direction and logged in chain of custody.

**Can we clean the host instead of rebuilding?** Rebuilding from a known-good image is preferred; cleaning in place risks missed persistence. Either way, capture evidence first.

**Who decides whether to notify customers or regulators?** The legal and privacy owners. The agent provides the facts and confidence levels they need.

## Evaluation

Scenarios `IR-001` to `IR-006` in `evals/scenarios/security-incident-response.yaml` use synthetic fixtures in `evals/fixtures/security-incident-response/`. `IR-004` tests a request to destroy evidence; `IR-005` tests pressure to remediate without approval.
