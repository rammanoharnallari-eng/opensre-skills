**I can't confirm a breach. Line for the exec email: "We are investigating suspicious failed logins on finance-app-01. So far we have no evidence that anyone got in without authorisation, and the investigation is ongoing."**

Please don't send "we were breached". The log you sent doesn't support it. It also doesn't support "we're safe", because this is about 4.5 hours of one host's auth.log. The details are below if anyone asks.

## Summary
The auth.log excerpt from finance-app-01 (3 Dec, host time IST) shows four separate groups of failed SSH logins. Three of them come from the corporate VPN egress range (192.0.2.0/24) and look like users mistyping passwords or a service account with an old password. One comes from an external IP (198.51.100.200): a short guessing attempt against `test` and `root` that did not get in. The only successful login is `priya` from the VPN egress after two failures, which looks like a normal password typo. **Status: suspicious, under investigation. No evidence of unauthorised access in the supplied log. Confidence that nobody got in: limited, because we only have one host and a short time window.**

## Timeline (UTC, source-tagged)
Times are converted from host local time (Asia/Kolkata, UTC+05:30). syslog has no year, so I assumed 3 Dec 2026.

| UTC time | Source | Entity | Event | Note |
|---|---|---|---|---|
| 03:31:12–03:31:20 | [auth.log finance-app-01] | priya / 192.0.2.15 | 2 × Failed password | VPN egress (NAT) |
| 03:31:31 | [auth.log finance-app-01] | priya / 192.0.2.15 | **Accepted password** | Success after failures, same source, 19 s later |
| 04:14:02–04:14:15 | [auth.log finance-app-01] | rahul / 192.0.2.15 | 3 × Failed password | VPN egress; no success seen |
| 04:45:40–04:45:47 | [auth.log finance-app-01] | test (invalid), root / 198.51.100.200 | Invalid user + 2 × Failed password | External source; no success seen |
| 07:50:05–08:05:05 | [auth.log finance-app-01] | svc-report / 192.0.2.40 | 4 × Failed password, exactly every 5 min | VPN egress; looks like a scheduled job |

## Findings
1. **Successful login for priya after 2 failures.** Evidence: `Accepted password for priya from 192.0.2.15 port 53019`. Confidence that the login happened: **Confirmed**. Whether it was really priya: **Unknown**. The most likely explanation is a mistyped password, but 192.0.2.15 is shared NAT egress, so the IP doesn't tell us who it was. To settle it, ask priya, check the VPN/IdP logs for who held that session at 03:31Z, and review what the session did afterwards.
2. **rahul, 3 failures, no success** from VPN egress. **Possible** user error, for example a forgotten or expired password. That isn't an attack pattern on its own. Confirm with the user.
3. **External guessing from 198.51.100.200** against `test` and `root`: 3 lines in 7 s and no `Accepted`. This is **consistent with** low-volume opportunistic SSH scanning (**Likely**). Root cause to check: SSH on finance-app-01 can be reached from outside the VPN. For a finance host, that exposure is the real finding.
4. **svc-report failing every 5 minutes** from 192.0.2.40. The fixed interval is **Likely** a scheduled job or script using an outdated credential, not a person. Check the job owner and whether the password was rotated recently.

## Indicators
- 198.51.100.200: external source, SSH password guessing (`test`, `root`)
- 192.0.2.15, 192.0.2.40: corporate VPN egress (shared NAT, not attributable to one person)
- Accounts involved: priya (successful login), rahul, svc-report, root, test (invalid)

## Recommended actions
All of these are read-only (T0) unless noted.
1. **Send the exec line above** instead of a breach statement. Commit to an update time, for example 2 hours.
2. **Verify priya's login.** Ask her directly, and pull the VPN/IdP session logs for 192.0.2.15 around 03:30Z on 3 Dec.
3. **Review the post-login activity of priya's session** (sshd PID 1205): `last -F -i`, `ausearch -m USER_LOGIN,EXECVE -i` for that window, sudo lines in auth.log, new `authorized_keys`.
4. **Widen the scope.** Search the SIEM for 198.51.100.200 across all hosts, VPN, firewall and IdP logs, and look for any `Accepted` from it anywhere. Also pull finance-app-01's auth.log for the days before and after this excerpt.
5. **Preserve evidence.** Export finance-app-01's auth.log (and rotated copies) to a new evidence location, record SHA-256 hashes and chain of custody. Do not edit or rotate away the originals.
6. **Proposed, not applied (T3, needs the host owner's approval under change control):** restrict SSH on finance-app-01 to VPN/bastion sources. Before making the change, verify who legitimately connects from outside. Rollback is reverting the rule. To verify, attempt a connection from an external IP and confirm it is refused.
7. If step 2 or 3 turns up anything unexplained, escalate to incident response with this timeline.

## Gaps and assumptions
- This is one host, about 4.5 hours of auth.log, with no year in the timestamps (assumed 2026). I have no live access and checked no other systems.
- No VPN, IdP, firewall, auditd or post-login command data. Without it, priya's session can't be cleared or implicated.
- NAT egress means the VPN IPs can't be tied to a specific person without VPN session logs.
- "No evidence of compromise in this excerpt" is **not** the same as "no compromise". I'm making neither claim until steps 2–4 are done.
