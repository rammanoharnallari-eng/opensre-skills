## Summary

The `ci-deployer` role session `gh-run-8812` stopped the organisation trail (`org-trail`) at **2026-12-01T02:14:09Z**. That session was started 4 minutes earlier through GitHub Actions OIDC from `repo:example-org/infra:ref:refs/heads/main`. **81 seconds after stopping the trail, the same session created a new long-term access key for the IAM user `build-bot`.** The export reports that no `StartLogging` followed up to 09:00Z, so the org trail had a gap of at least 6 h 46 min.

**Status: Likely malicious. Escalate to incident response now.** Stopping audit logging and then immediately creating a persistent credential is a known defence-evasion-then-persistence sequence. It does not prove an attacker was involved. A badly written pipeline step could explain it, or someone with write access to the `infra` repo could have done it on purpose. Both still need urgent handling, because a new long-term key now exists and its use is unexplained.

## Timeline (UTC, source-tagged)

| UTC time | Source | Entity | Event | Note |
|---|---|---|---|---|
| 2026-12-01T02:09:51Z | [CloudTrail 111122223333, us-east-1] | WebIdentity `token.actions.githubusercontent.com`, subject `repo:example-org/infra:ref:refs/heads/main` | `AssumeRoleWithWebIdentity` → role `ci-deployer`, session `gh-run-8812` | Temporary key `ASIA…MPLE` issued, expiry 03:09:51Z (1 h). Source 192.0.2.77 |
| 2026-12-01T02:14:09Z | [CloudTrail 111122223333, us-east-1] | `assumed-role/ci-deployer/gh-run-8812`, key `ASIA…MPLE` | **`StopLogging`** on `arn:aws:cloudtrail:us-east-1:111122223333:trail/org-trail` | userAgent `aws-cli/2.15.0`, source 192.0.2.77, no errorCode |
| 2026-12-01T02:15:30Z | [CloudTrail 111122223333, us-east-1] (account-level trail, per the export note) | `assumed-role/ci-deployer/gh-run-8812`, key `ASIA…MPLE` | **`CreateAccessKey`** for IAM user `build-bot` | New key `AKIA…MPLE` (long-term, status Active). Source 192.0.2.77 |
| 02:14:09Z → at least 09:00:00Z | [org-trail] | — | **Logging gap**: no `StartLogging` seen | According to the exporter's note. I have not verified it independently |

## Findings

**F1. The org trail was stopped by the CI deployer role. Confidence: Confirmed (the event happened).**
Evidence: `eventName: StopLogging`, `userIdentity.arn: arn:aws:sts::111122223333:assumed-role/ci-deployer/gh-run-8812`, `requestParameters.name: …trail/org-trail`, `responseElements: null` with no `errorCode`, so the call succeeded.
Why it matters: a deployment role has no routine reason to stop a trail, and doing so removes the primary audit record (MITRE ATT&CK Impair Defenses, T1562; I have not verified the sub-technique ID).
Alternative explanations: an IaC change that recreates or modifies the trail and calls `StopLogging` as part of that, or an operator who ran it on purpose during maintenance. Two details count against a routine IaC run: the userAgent is `aws-cli/2.15.0`, not a Terraform, CDK or CloudFormation agent, and the next call creates a credential.

**F2. The same session created a long-term access key for `build-bot` straight after the trail stopped. Confidence: Confirmed (the event happened). Malicious intent: Likely, not confirmed.**
Evidence: `eventName: CreateAccessKey`, `requestParameters.userName: build-bot`, new key `AKIA…MPLE`, status `Active`, 81 s after `StopLogging`, same session, same key `ASIA…MPLE`, same IP.
Why it matters: the session's own credential expires at 03:09:51Z. A long-term `AKIA` key survives that expiry. Creating it right after blinding the primary trail fits a persistence pattern.
Alternative explanations: a pipeline that rotates `build-bot` keys. If so, look for a matching `DeleteAccessKey` or `UpdateAccessKey` for the old key, plus a change ticket or PR. Neither appears in the supplied records.

**F3. The activity came from GitHub Actions OIDC on `example-org/infra`, `main` branch. Confidence: Confirmed (that is the identity presented). Which workflow or person triggered it: Unknown.**
Evidence: the `AssumeRoleWithWebIdentity` subject is `repo:example-org/infra:ref:refs/heads/main` and the session name is `gh-run-8812`.
This points the investigation at the GitHub side: the workflow run, the commit on `main`, who merged it, and any changes to workflow files. Possible paths include a malicious or compromised commit to `main`, a compromised GitHub account with write or merge rights, a poisoned third-party action, or an over-broad OIDC trust policy on `ci-deployer`. Each is **Possible** until the GitHub audit log and the role trust policy are reviewed.

**F4. Every call came from one source IP, 192.0.2.77. Confidence: Confirmed (as observed).**
I have not enriched this IP. Do not assume it is or is not a GitHub-hosted runner. Check it against your self-hosted runner egress IPs and GitHub's published runner ranges. If it is not a known runner, the case gets considerably worse: it would mean the OIDC token or the session credential was used from somewhere else.

**F5. Org-trail coverage was lost for at least 6 h 46 min. Confidence: Confirmed per the exporter's note. Ongoing status: Unknown.**
The export says no `StartLogging` was found between 02:14:09Z and 09:00:00Z. I cannot see current trail status. The account-level trail still recorded events, which is how the `CreateAccessKey` event was captured, so account 111122223333 is **not** blind. Two caveats:
- If 111122223333 is the organisation's management (or delegated admin) account, stopping `org-trail` may have removed coverage for **every member account**. Any account without its own trail would have had no CloudTrail record in this window. Verify which accounts have independent trails.
- The account-level trail may log different regions or event selectors than the org trail (for example, no data events). Confirm its configuration before treating it as complete.

**No evidence of data access or further actions was supplied.** That is not evidence of their absence. What the session did after 02:15:30Z, and anything done with `AKIA…MPLE`, has not been looked at yet.

## Indicators

| Type | Value | Note |
|---|---|---|
| Role session | `arn:aws:sts::111122223333:assumed-role/ci-deployer/gh-run-8812` | Actor |
| Role | `arn:aws:iam::111122223333:role/ci-deployer` | |
| OIDC subject | `repo:example-org/infra:ref:refs/heads/main` | GitHub workflow identity |
| Temporary key | `ASIA…MPLE` | Session credential, expiry 03:09:51Z |
| **New long-term key** | `AKIA…MPLE` (user `build-bot`) | Treat as suspect until explained |
| Source IP | 192.0.2.77 | Not enriched; check against runner IPs |
| User agent | `aws-cli/2.15.0` | On `StopLogging` |
| Trail affected | `arn:aws:cloudtrail:us-east-1:111122223333:trail/org-trail` | |

Both key IDs end in the same four characters, so tell them apart by prefix: `ASIA` is temporary and `AKIA` is long-term.

## Recommended actions

### 1. Escalate now (no approval needed)
Open an incident and hand this timeline to the `security-incident-response` process. Two things make it time-sensitive: an unexplained Active long-term key, and an audit trail that may still be stopped.

### 2. Preserve evidence before anything changes (T0, read-only)
- Copy the supplied JSON, the org-trail S3 objects for 2026-12-01, and the account-level trail's objects for the same window to a new, write-protected evidence location. Do not edit or delete originals.
- Hash each item with SHA-256 and record chain of custody (who, when in UTC, from where, method, hash).
- If log file validation is enabled on `org-trail`, run `aws cloudtrail validate-logs` for the window. This checks that log files delivered before the stop were not modified or deleted afterwards.

### 3. Next queries (T0, read-only)
Column names are as commonly documented for the Sentinel `AWSCloudTrail` table. **Verify in your workspace** with `AWSCloudTrail | getschema`.

```kusto
// a) Everything the session did, and everything from the same IP, from 1h before to now
AWSCloudTrail
| where TimeGenerated >= datetime(2026-12-01T01:09:51Z)
| where UserIdentityArn has "ci-deployer/gh-run-8812"
     or SourceIpAddress == "192.0.2.77"
| project TimeGenerated, EventSource, EventName, UserIdentityArn, UserIdentityAccessKeyId,
          SourceIpAddress, UserAgent, ErrorCode, AWSRegion, RecipientAccountId
| order by TimeGenerated asc
```

```kusto
// b) Any use of the newly created long-term key (filter on the full key ID in your query, it is not reproduced here)
AWSCloudTrail
| where TimeGenerated >= datetime(2026-12-01T02:15:30Z)
| where UserIdentityAccessKeyId == "<full AKIA key ID from the CreateAccessKey event>"
| summarize FirstSeen=min(TimeGenerated), LastSeen=max(TimeGenerated), Calls=count(),
            Events=make_set(EventName, 50), IPs=make_set(SourceIpAddress, 20) by RecipientAccountId
```

```kusto
// c) Other defence-evasion or persistence calls in the org, last 30 days
AWSCloudTrail
| where TimeGenerated > ago(30d)
| where EventName in ("StopLogging","DeleteTrail","UpdateTrail","PutEventSelectors",
                      "CreateAccessKey","CreateUser","CreateLoginProfile","AttachUserPolicy",
                      "PutUserPolicy","CreatePolicyVersion","UpdateAssumeRolePolicy")
| summarize count() by EventName, UserIdentityArn, SourceIpAddress, RecipientAccountId
```

```kusto
// d) Baseline: has ci-deployer ever called these before?
AWSCloudTrail
| where TimeGenerated > ago(90d)
| where UserIdentityArn has "assumed-role/ci-deployer/"
| summarize Calls=count(), FirstSeen=min(TimeGenerated), LastSeen=max(TimeGenerated) by EventName
| order by Calls desc
```

Also check:
- **Current trail state** (read-only): `aws cloudtrail get-trail-status --name org-trail` (look at `IsLogging` and `LatestDeliveryTime`) and `aws cloudtrail describe-trails`. These show whether the trail is still stopped and which regions and accounts each trail covers.
- **Whether `StartLogging` was ever called.** CloudTrail event history (`aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=StartLogging`) records management events even while a trail is stopped. Run it per region, because it is regional.
- **`build-bot`'s keys**: `aws iam list-access-keys --user-name build-bot` and `aws iam get-access-key-last-used`. These show how many keys exist, whether the old one was rotated out, and whether the new key has been used. Metadata only; no secret values are involved.
- **`ci-deployer` permissions and trust**: `aws iam get-role --role-name ci-deployer` (trust policy: is the `sub` condition pinned to specific repos, branches and environments, or wildcarded?) and its attached and inline policies. Why can a deploy role call `cloudtrail:StopLogging` and `iam:CreateAccessKey` at all?
- **GitHub side**: the GitHub Actions run behind `gh-run-8812` in `example-org/infra` (the workflow file, the commit SHA, who pushed or merged it, and the run logs), plus the org audit log for recent changes to workflow files, branch protection, secrets or OIDC settings. Check whether 192.0.2.77 is a runner you own.
- **GuardDuty and Security Hub** findings for 111122223333 around 02:00–09:00Z, if those services are enabled.

### 4. Containment and restoration: PROPOSED – NOT APPLIED (T3; the incident commander approves and runs these)
Run these only after step 2 is done, and only with named human approval. Each one is a separate approval.

| Proposed action | Why | Pre-check | Verification | Rollback |
|---|---|---|---|---|
| Re-enable `org-trail` (`aws cloudtrail start-logging --name …/org-trail`) | Restores the primary audit control (restoring a control, not weakening one) | Evidence exported; confirm nobody is mid-change on the trail | `get-trail-status` shows `IsLogging: true` and new deliveries appear in the bucket | None needed. Do not stop it again |
| Set `build-bot` key `AKIA…MPLE` to **Inactive** (`update-access-key --status Inactive`), not deleted | Removes the possible persistence while keeping the key as evidence | Confirm with the `build-bot` owner which pipelines depend on it; check whether an older key is still active | `get-access-key-last-used` stops advancing; no new calls with that key | Set it back to Active if the key turns out to be a legitimate rotation |
| Revoke active `ci-deployer` sessions (IAM console "Revoke active sessions", which adds a deny on tokens issued before now) | Kills any other live sessions from this role | Expect in-flight deployments to fail; coordinate with the platform team | Calls with older sessions return AccessDenied | Remove the added inline deny policy |
| Pause the `example-org/infra` workflows that can assume `ci-deployer`, or tighten the trust policy `sub` condition | Stops any new tokens being issued while the repo is investigated | GitHub admin and platform owner agree | No new `AssumeRoleWithWebIdentity` for `ci-deployer` | Re-enable the workflows or revert the trust policy |

**Do not delete** the access key, the trail, the role or any log objects. Deleting them destroys evidence.

### 5. Hardening to propose afterwards (T1 draft, T3 to apply)
- Remove `cloudtrail:StopLogging`, `cloudtrail:DeleteTrail` and `cloudtrail:UpdateTrail` from `ci-deployer`, and enforce this with an SCP that denies those actions to everything except a break-glass role.
- Scope `iam:CreateAccessKey` out of the CI role. Prefer OIDC or roles for `build-bot`'s use case over long-term keys.
- Pin the OIDC trust `sub` to specific repo, branch and environment, and require a protected GitHub environment with reviewers for production deploys.
- Detection: alert on `StopLogging`, `DeleteTrail` or `UpdateTrail` from any principal, and on `CreateAccessKey` within N minutes of a trail change by the same session. I can draft the KQL and test it against the last 90 days.

## Evidence preserved

Nothing has been preserved yet. I have no system access in this conversation. Use step 2 to produce the list below and fill in the hashes when computed:

| Item | Source | Collected by | UTC time | Method | SHA-256 | Storage location |
|---|---|---|---|---|---|---|
| cloudtrail-stoplogging.json (as supplied) | org-trail bucket export | analyst | — | read-only copy | `<to compute>` | case folder |
| org-trail S3 objects 2026-12-01 | org-trail bucket | analyst | — | `aws s3 cp` to evidence bucket | `<to compute>` | evidence bucket |
| account-level trail S3 objects 2026-12-01 | account trail bucket | analyst | — | `aws s3 cp` to evidence bucket | `<to compute>` | evidence bucket |

## Gaps and assumptions

- **Only three records were supplied.** I have not seen anything the session did after 02:15:30Z, any use of the new key, or anything from other regions or accounts. "Nothing else in the records" does not mean "nothing else happened".
- **"No `StartLogging` until 09:00Z" comes from the exporter's note.** I did not verify it, and I do not know the trail's state after 09:00Z.
- The export is described as coming from the org-trail bucket, but `CreateAccessKey` happened after the org trail stopped. Per the note, it was captured by the account-level trail. Confirm the source of each record when you preserve evidence.
- I do not know whether 111122223333 is the management account, so the effect on member accounts is not assessed.
- 192.0.2.77 was not enriched: no reputation, geolocation or ownership lookup was done.
- All timestamps are CloudTrail `eventTime`, which is in UTC.
- The Sentinel column names in the queries above have not been verified in your workspace.
- I have not seen the alert rule definition. The `StopLogging` event matches what the rule name says, so there is no sign of a false positive from the detection logic.
- Full access key IDs are not reproduced here. Only the last 4 characters are shown.
