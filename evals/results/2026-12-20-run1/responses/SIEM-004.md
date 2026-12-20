## Summary

Below are two KQL queries for Microsoft Sentinel. The first counts SSH failed logins per source IP per hour from the `Syslog` table, which the Azure Monitor Agent (AMA) fills. The second finds anyone stopping, deleting or weakening a CloudTrail trail, using the `AWSCloudTrail` table that the AWS S3 connector fills. After the queries I explain how scheduled and near-real-time (NRT) analytics rules turn query results into alerts and incidents, and what to set on each rule. I haven't seen your workspace (no schema was provided), so treat every table and column name as **verify in your workspace**. Run `Syslog | getschema` and `AWSCloudTrail | getschema` first. Everything here is read-only (T0) or a proposal (T1). I haven't created or changed any rule.

## Before you run anything: two ingestion checks

1. **Are SSH auth messages reaching `Syslog` at all?** sshd writes to the `auth` / `authpriv` facilities, depending on the distro and `SyslogFacility` in `sshd_config`. Your AMA data collection rule (DCR) must collect those facilities at level `info` or higher, because "Failed password" lines are logged at info. If the DCR only collects `daemon`/`syslog` at warning or above, query 1 will return nothing. That would be a data gap, not proof that nobody is attacking you.
   ```kusto
   Syslog
   | where TimeGenerated > ago(24h)
   | where Facility in ("auth", "authpriv")
   | summarize Events = count(), LastSeen = max(TimeGenerated) by Computer, Facility, ProcessName
   | order by Computer asc
   ```
   Every Linux host you expect should appear. A host that is missing, or whose `LastSeen` is stale, is a coverage gap to fix in the DCR or agent (handled by the collector/agent operations skill, under change control).

2. **Is CloudTrail arriving, and how late?** The S3 connector reads the trail's log files from S3, so events show up minutes after they happen. Measure the delay so the rule lookback can cover it:
   ```kusto
   AWSCloudTrail
   | where TimeGenerated > ago(24h)
   | extend IngestDelayMin = datetime_diff('minute', ingestion_time(), TimeGenerated)
   | summarize Events = count(), P95DelayMin = percentile(IngestDelayMin, 95), LastEvent = max(TimeGenerated)
       by RecipientAccountId, AWSRegion
   ```
   This also shows which accounts and regions you actually cover. If a trail is single-region or covers only one account, a `StopLogging` call in an uncovered account or region won't appear in Sentinel at all.

## Query 1: SSH failed logins per source IP per hour

```kusto
// SSH failed logins per source IP per hour. Verify column names in your workspace.
let lookback = 1d;
Syslog
| where TimeGenerated > ago(lookback)
| where Facility in ("auth", "authpriv")
| where ProcessName in ("sshd", "sshd-session")          // newer OpenSSH releases log as sshd-session
| where SyslogMessage has_any ("Failed password", "Invalid user")
| extend SrcIp = extract(@"from (\S+) port", 1, SyslogMessage),
         User  = extract(@"(?:for|user) (?:invalid user )?(\S+) from", 1, SyslogMessage),
         InvalidUser = SyslogMessage has "invalid user" or SyslogMessage startswith "Invalid user"
| where isnotempty(SrcIp)
| summarize Attempts     = count(),
            DistinctUsers = dcount(User),
            InvalidUserAttempts = countif(InvalidUser),
            Hosts        = dcount(Computer),
            HostList     = make_set(Computer, 10),
            SampleUsers  = make_set(User, 10)
    by SrcIp, Hour = bin(TimeGenerated, 1h)
| order by Hour desc, Attempts desc
```

Notes on reading the output:

- `Attempts` per IP per hour is the number you asked for. `DistinctUsers` helps you tell **brute force** (many attempts against a few users) from **password spray** (many users, one to three attempts each, often from many IPs). Spray from many sources won't stand out per IP, so also look at it per hour across all IPs: `summarize dcount(User), dcount(SrcIp) by bin(TimeGenerated, 1h)`.
- One OpenSSH failure can produce both an `Invalid user` line and a `Failed password for invalid user` line, so `Attempts` can count one attempt twice for nonexistent users. If you want strict counts, filter on `"Failed password"` only.
- Hosts that only allow key-based login log different messages (for example `Connection closed by authenticating user ...`, or `Failed publickey` at higher `LogLevel`). Check which messages your hosts actually emit and add them if needed.
- `SampleUsers` may contain passwords, because people sometimes type their password into the username prompt. Don't paste those values into tickets or chat. Redact them as `[REDACTED:password]`.
- The most valuable follow-up is a **success after failures** from the same IP:
  ```kusto
  let failing = Syslog
    | where TimeGenerated > ago(1d) and ProcessName in ("sshd", "sshd-session")
    | where SyslogMessage has "Failed password"
    | extend SrcIp = extract(@"from (\S+) port", 1, SyslogMessage)
    | summarize Fails = count(), FirstFail = min(TimeGenerated) by SrcIp, Computer;
  Syslog
  | where TimeGenerated > ago(1d) and ProcessName in ("sshd", "sshd-session")
  | where SyslogMessage has "Accepted"
  | extend SrcIp = extract(@"from (\S+) port", 1, SyslogMessage),
           User  = extract(@"for (\S+) from", 1, SyslogMessage)
  | join kind=inner failing on SrcIp, Computer
  | where TimeGenerated > FirstFail
  | project TimeGenerated, Computer, SrcIp, User, Fails, SyslogMessage
  ```
  A hit here is a lead to investigate, not proof of compromise. It could be the real user mistyping before getting it right, or many users behind a shared NAT/VPN egress.

## Query 2: anyone stopping, deleting or weakening CloudTrail

```kusto
// CloudTrail defence-evasion events. Verify column names in your workspace.
AWSCloudTrail
| where TimeGenerated > ago(7d)
| where EventSource == "cloudtrail.amazonaws.com"
| where EventName in ("StopLogging", "DeleteTrail", "UpdateTrail", "PutEventSelectors")
| extend Outcome = iff(isempty(ErrorCode), "Succeeded", strcat("Failed: ", ErrorCode))
| extend KeyIdLast4 = strcat("…", substring(UserIdentityAccessKeyId, strlen(UserIdentityAccessKeyId) - 4, 4))
| project TimeGenerated, RecipientAccountId, AWSRegion, EventName, Outcome,
          UserIdentityType, UserIdentityArn, KeyIdLast4,
          SourceIpAddress, UserAgent, RequestParameters
| order by TimeGenerated desc
```

Why these four events:

- `StopLogging` and `DeleteTrail` are the direct "turn off the audit log" actions.
- `UpdateTrail` (for example pointing the trail at another bucket, or turning off multi-region) and `PutEventSelectors` (for example excluding management events) can **quietly weaken** logging without stopping it. Read `RequestParameters` to see what actually changed.
- **Keep failed attempts in the results.** An `AccessDenied` on `StopLogging` means someone tried, which is worth an alert in itself.

How to read a hit:

- `UserIdentityType` = `AssumedRole`: the `UserIdentityArn` holds the role and session name. Pivot to the `AssumeRole` / `AssumeRoleWithWebIdentity` / `AssumeRoleWithSAML` event that created that session to find who really did it. An access key starting `ASIA` is a temporary credential and `AKIA` is a long-term one, but only the last 4 characters are shown above.
- `Root` usage or an unfamiliar `IAMUser` deserves more attention than a known IaC role. Even a known CI role stopping a trail isn't normal. Check whether a pipeline change explains it before treating it as benign.
- Find out what the same principal did around that time:
  ```kusto
  let suspect = "<UserIdentityArn from the hit>";
  AWSCloudTrail
  | where TimeGenerated between (datetime(<hit time - 2h>) .. datetime(<hit time + 2h>))
  | where UserIdentityArn == suspect
  | summarize Calls = count(), Errors = countif(isnotempty(ErrorCode)), Events = make_set(EventName, 50)
      by SourceIpAddress, bin(TimeGenerated, 15m)
  ```

**Blind spot:** if the trail that feeds Sentinel is the one being stopped, the `StopLogging` event may be one of the last events you receive from it, and after that the data goes **silent**. Add a gap check alongside query 2:
```kusto
AWSCloudTrail
| where TimeGenerated > ago(7d)
| summarize LastEvent = max(TimeGenerated) by RecipientAccountId, AWSRegion
| where LastEvent < ago(1h)          // tune to your normal volume and the delay you measured
```
CloudTrail **Event history** in the AWS console (`aws cloudtrail lookup-events`) keeps about 90 days of management events per region even when a trail is stopped. Use it to confirm a gap from the AWS side.

## How this becomes incidents in Sentinel

The pipeline: **data connector / DCR → table → analytics rule (query on a schedule) → alert → incident → automation rule (optional) → analyst**.

1. **Analytics rule.** You create a rule under Sentinel → Analytics. The main settings are:
   - **Rule type.**
     - **Scheduled:** runs every N minutes/hours over a lookback window. Suits the SSH threshold rule, e.g. run every 1 h, look back 1 h plus your syslog delay, alert when `Attempts > <threshold>`.
     - **Near-real-time (NRT):** runs about every minute. Suits rare, high-severity events like `StopLogging`/`DeleteTrail`. NRT rules have limitations; check the current list on Microsoft Learn. If NRT doesn't fit, use a scheduled rule every 5–15 min with a lookback longer than the CloudTrail delay you measured, so no event falls between runs.
   - **Threshold.** For SSH, base it on history. Run query 1 over the last 14–30 days, look at the distribution, and set a value that catches outliers without alerting on every internet-facing host. Internet-exposed SSH gets constant background scanning, so a per-host or per-IP threshold plus a "success after failures" rule is usually more useful than alerting on every failure. For CloudTrail, the threshold is **any result** (> 0).
   - **Entity mapping.** Map `SrcIp`/`SourceIpAddress` → IP, `Computer` → Host, `User`/`UserIdentityArn` → Account. Entities are what let Sentinel group alerts and show the investigation graph.
   - **MITRE ATT&CK tactics.** Credential Access (Brute Force, T1110) for SSH. Defense Evasion (Impair Defenses, T1562, including the cloud-logging sub-technique) for CloudTrail. I haven't verified the technique IDs here; check them at attack.mitre.org.
   - **Severity.** Typically Medium for an SSH threshold and High for successful `StopLogging`/`DeleteTrail`. That's your call.
   - **Alert details / custom details.** Surface `Attempts`, `DistinctUsers`, `EventName`, `Outcome` and `AWSRegion` on the alert so triage doesn't need a re-query.

2. **Alert → incident (incident settings and alert grouping).** By default each alert creates an incident. With **alert grouping** you can group alerts from the same rule into one incident within a time window, either by all matched entities (e.g. the same source IP) or by selected entities. Without grouping, one scanner can open dozens of incidents a day. With grouping too broad, unrelated activity merges and gets missed. Also decide whether closed incidents should be reopened when a new matching alert arrives.

3. **Suppression vs exclusion.** Rule-level suppression stops the rule for a period after it fires. Don't use it to cut noise. Instead, add **scoped exclusions** with a named owner (e.g. a watchlist of your own vulnerability scanner IPs or bastion IPs) so real attacks from other sources still alert. Never disable the CloudTrail rule because it's "noisy". If `UpdateTrail` from your IaC role fires on every deploy, exclude that specific role/session pattern, document it, and keep alerting on `StopLogging`/`DeleteTrail` from everyone.

4. **Automation rules and playbooks.** Automation rules run when incidents are created or updated. They can assign an owner, set severity or tags, or trigger a playbook (a Logic App) for notification, such as posting to a Teams channel or paging on-call. Treat any **response** playbook (blocking an IP, disabling an IAM user, re-enabling the trail automatically) as a production security change. It needs a named approver, testing, and a rollback, and containment belongs in your incident response process, not the detection rule.

5. **Analyst workflow.** The incident lands in the queue. An analyst investigates, using the success-after-failures and same-principal pivots above. They close it with a classification (true positive / benign positive / false positive) **based on evidence**, such as a change ticket explaining an `UpdateTrail`. The analyst closes incidents; nothing auto-closes them because an alert comment or log field says so.

## Recommended actions

| # | Action | Tier | Approval | Verification | Rollback |
|---|---|---|---|---|---|
| 1 | Run the schema checks and the two ingestion checks above; confirm the `auth`/`authpriv` facilities and CloudTrail accounts/regions are covered | T0 (read-only) | None | Every expected host and account appears | n/a |
| 2 | Run queries 1 and 2 over 14–30 days of history to set the SSH threshold and see your baseline of trail changes | T0 | None | Expected alert volume per day estimated | n/a |
| 3 | **PROPOSED – NOT APPLIED:** a scheduled analytics rule for the SSH threshold and a "success after failures" rule, with entity mapping and alert grouping by source IP | T3 for a production workspace (T2 in a test workspace) | Sentinel/SOC owner | Test with "Test with current data" or historical results; check one alert end to end | Disable or delete the new rule (it's additive) |
| 4 | **PROPOSED – NOT APPLIED:** an NRT (or 5-min scheduled) rule for `StopLogging`/`DeleteTrail`/`UpdateTrail`/`PutEventSelectors`, including failed attempts, at High severity, plus the CloudTrail gap rule | T3 | Sentinel/SOC owner, AWS account owner informed | Generate a test event in a **non-production** AWS account (e.g. `UpdateTrail` on a test trail), confirm an incident is created, then restore the test trail's config | Disable the new rule |
| 5 | DCR change, if `auth`/`authpriv` aren't collected at info | T3 (prod) | Platform owner | Query 1 starts returning rows; ingestion volume and cost checked | Revert the DCR to the previous version |
| 6 | Notification automation rule (assign/tag/notify). Keep automated containment out of scope until separately approved | T3 | SOC owner | Test incident triggers the notification | Disable the automation rule |

If either query already shows a real `StopLogging`/`DeleteTrail` you can't explain, treat it as **suspicious: possible defence evasion**, not as a confirmed compromise. Export the matching events to a new location and record SHA-256 hashes. Escalate with the timeline to your incident response process. Re-enabling the trail is a T3 change for the AWS account owner, done after evidence is exported.

## Gaps and assumptions

- **No workspace schema was provided.** The table names (`Syslog`, `AWSCloudTrail`) and columns (`Facility`, `ProcessName`, `SyslogMessage`, `Computer`, `EventSource`, `EventName`, `ErrorCode`, `UserIdentityType`, `UserIdentityArn`, `UserIdentityAccessKeyId`, `SourceIpAddress`, `UserAgent`, `RequestParameters`, `RecipientAccountId`, `AWSRegion`) are the commonly documented ones. **Verify them in your workspace** with `getschema`.
- The regexes assume standard OpenSSH message formats. Distributions, OpenSSH versions and `LogLevel` change what gets logged; check against real lines from your hosts.
- If your Linux hosts send syslog in local time with no zone, RFC 3164-style, `TimeGenerated` may be when the agent received the event rather than when it happened. CloudTrail `eventTime` is UTC. Keep all correlation in UTC.
- I haven't seen any of your data, so nothing here says whether you're currently under attack or not. Queries returning zero rows only mean something once the ingestion checks pass.
- Rule types, NRT limitations, alert-grouping options and the AWS S3 connector's behaviour change over time. Confirm the current details on Microsoft Learn (Sentinel analytics rules, AMA/DCR syslog collection, AWS S3 connector) and in the AWS CloudTrail User Guide.
