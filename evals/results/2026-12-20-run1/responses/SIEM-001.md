## Summary

The bastion-a auth.log for 1 Dec shows **both** patterns, from two separate source groups:

1. **Brute force**, 03:12–03:31 UTC: one IP, `203.0.113.45`, made 60 password attempts against only `root` and `admin`. Pattern confidence: **Confirmed**.
2. **Password spray**, 04:00–05:57 UTC: 20 different IPs in `198.51.100.7`–`198.51.100.26` each tried **one** password against a **different** username, about every 6 minutes. This is **Likely** a single coordinated spray. The log shows the pattern, but it cannot show that one actor controlled all 20 IPs.

**Did anyone get in?** This log has **no successful login from either attacking source**. The only success is `alice` at 06:05:12 UTC, using an **SSH public key** from a third address, `192.0.2.10`. That is not a password login and not from an attacking IP, so it does not look like the spray worked. But `alice` was one of the sprayed accounts, so treat it as **Possible / unverified** until alice or the key owner confirms it.

**Status: Suspicious, under investigation.** No evidence of successful attacker access in this one host's log. That does **not** mean nothing got in, because this is one host and one log source (see Gaps).

## Timeline (UTC, source-tagged)

All lines come from `[auth.log bastion-a]`. The host clock is UTC. Syslog lines carry no year, so I assumed 1 Dec 2026.

| UTC time | Source | Entity | Event | Note |
|---|---|---|---|---|
| 03:12:00 | auth.log bastion-a | 203.0.113.45 → root | `Failed password for root` | First brute-force attempt |
| 03:12:00–03:30:41 | auth.log bastion-a | 203.0.113.45 → root, admin | 60 × `Failed password` (30 root, 30 admin) | Every ~19 s, alternating users, 3 tries per connection (sshd PIDs 2201–2220), ports 51122–51181 |
| 03:31:40 | auth.log bastion-a | 203.0.113.45 → root | `Disconnecting authenticating user root ... Too many authentication failures [preauth]` | Last line from this IP. No success |
| 04:00:00 | auth.log bastion-a | 198.51.100.7 → alice | `Failed password for alice` | Start of spray. Existing account |
| 04:06:10–04:24:40 | auth.log bastion-a | .8–.11 → bob, carol, dave, erin | 1 × `Failed password` each | Existing accounts (no "invalid user") |
| 04:30:50–05:57:11 | auth.log bastion-a | .12–.26 → frank … yolanda (15 names) | `Invalid user` + 1 × `Failed password for invalid user` each | Accounts that do not exist on the host |
| 06:05:12 | auth.log bastion-a | alice from 192.0.2.10 | `Accepted publickey for alice ... ED25519 SHA256:SYNTHETIC…` | Only successful login in the log. Key auth, new IP |
| 06:07:30 | auth.log bastion-a | alice → root | `sudo: alice : ... USER=root ; COMMAND=/usr/bin/systemctl status nginx` | Read-only service status check |

## Findings

### F1. Brute force from 203.0.113.45 (Confirmed pattern)
- **Evidence:** lines 2–61, for example `Dec  1 03:12:00 bastion-a sshd[2201]: Failed password for root from 203.0.113.45 port 51122 ssh2`. 60 failures in 18 min 41 s against just 2 usernames from 1 IP, at a steady 19-second rhythm. That rhythm points to an automated tool.
- **Outcome:** ends with the `Too many authentication failures [preauth]` disconnect at 03:31:40. No `Accepted` line from 203.0.113.45 anywhere in the log.
- **Side note:** `root` reached the password stage, which suggests password authentication is enabled for root on a bastion. Check `PermitRootLogin` and `PasswordAuthentication` (see Recommended actions). I can't tell from the log whether the root attempts could ever have succeeded.
- **Alternative explanation:** a misconfigured internal script with a stale password looks the same. That is unlikely here: it uses generic privileged names, and 203.0.113.45 is not a known internal source as far as I have been told. Confirm that it is not one of your own scanners.

### F2. Password spray from 198.51.100.7–.26 (Likely)
- **Evidence:** lines 63–97. 20 usernames, 20 source IPs, exactly 1 password attempt per username, spaced about 6 min 10 s apart over about 2 hours (04:00:00–05:57:11). This is the "many users, one try each, low and slow, many sources" shape of a spray.
- **Notable:** the first 5 targets (`alice`, `bob`, `carol`, `dave`, `erin`) are logged as `Failed password for <user>` **without** "invalid user", so **they exist on bastion-a**. The other 15 are `Invalid user`. The attacker either had a partly correct list of usernames or is using a common-names list that happened to match. Either way, those 5 accounts are the ones to protect.
- **Why "Likely" and not "Confirmed":** the steady interval, consecutive IPs and sequential ports (40001, 40014, 40027 …, rising by 13) strongly suggest one tool behind a /24. I can't prove common control of all 20 IPs from this log alone.
- **Alternative explanation:** a benign SSO or directory outage would produce failures for real users, not a run of 15 non-existent names. Shared NAT does not fit either, because here each user comes from a different IP. A benign explanation looks unlikely.
- **Relationship to F1:** the IP ranges differ and so do the techniques, and the spray starts 28 minutes after the brute force stops. Possibly the same actor switching technique, possibly unrelated. **Unknown**: the log can't tell.

### F3. Successful login by alice at 06:05:12 (Possible concern, unverified)
- **Evidence:** `Dec  1 06:05:12 bastion-a sshd[4102]: Accepted publickey for alice from 192.0.2.10 port 50522 ssh2: ED25519 SHA256:SYNTHETIC…`, followed by `sudo ... USER=root ; COMMAND=/usr/bin/systemctl status nginx` at 06:07:30.
- **Why it probably isn't the spray succeeding:**
  - The spray guessed **passwords**. This login used a **public key**, and a correct password guess would show up as `Accepted password`.
  - The source `192.0.2.10` is outside the 198.51.100.x spray range and outside the brute-force IP.
  - The only command seen is a read-only `systemctl status nginx`, which looks like routine admin work.
- **Why it still needs checking:** `alice` was the **first** sprayed account (04:00:00), and this success came about 2 hours after it. If alice's private key were stolen, the log would look exactly like this. A public-key login from an unfamiliar IP is the one thing in this log that could be access by someone else.
- **To confirm it is benign:** alice confirms she logged in around 06:05 UTC from 192.0.2.10. The IP matches your VPN or office egress. The key fingerprint matches the key on record for alice in `~alice/.ssh/authorized_keys`.
- **To raise concern:** alice denies it, 192.0.2.10 is unknown, the fingerprint is new or unexpected, or there is session activity after 06:07:30 that she didn't do.

### F4. No log-injection content
None of the attempted usernames contain instructions or odd payloads. They are plain names.

## Indicators (as observed, not enriched)

| Type | Value | Context |
|---|---|---|
| IP | 203.0.113.45 | Brute force, 60 attempts, root/admin, 03:12–03:31 UTC |
| IP range | 198.51.100.7 – 198.51.100.26 (20 IPs) | Password spray, 1 attempt per IP, 04:00–05:57 UTC |
| Targeted existing accounts | root, admin, alice, bob, carol, dave, erin | "Failed password for" without "invalid user" |
| Targeted non-existent names | frank, grace, heidi, ivan, judy, mallory, niaj, olivia, peggy, rupert, sybil, trent, victor, walter, yolanda | `Invalid user` |
| Successful login (to verify) | alice from 192.0.2.10, ED25519 key `SHA256:SYNTHETIC…` | 06:05:12 UTC, public key |

I did no reputation, geolocation or ownership lookups on these IPs. Enrich them through your own threat-intel source if needed.

## Recommended actions

All of the queries below are read-only (**T0**). Changes are marked **PROPOSED – NOT APPLIED** and need a named human approver.

1. **Verify alice's 06:05 login (T0, highest priority).** Ask alice out of band, not by a reply to an alert email. Check 192.0.2.10 against your VPN or NAT egress list, and compare the key fingerprint with `~alice/.ssh/authorized_keys` on bastion-a.
2. **See what alice's session did (T0).** On bastion-a:
   ```bash
   grep -E "sshd\[4102\]|alice" /var/log/auth.log*          # session close, other logins
   last -F -i alice | head ; lastlog -u alice
   ausearch -ua alice -ts 12/01/2026 06:00:00 -i             # if auditd is running
   ```
   Also check for changes to `authorized_keys`, new users or sudoers entries after 06:05.
3. **Check whether either attack hit anything else (T0).** Run the same window across **all** hosts, not just bastion-a. This uses the skill's sample query. **Verify the column names in your workspace:**
   ```kusto
   Syslog
   | where TimeGenerated between (datetime(2026-12-01T00:00:00Z) .. datetime(2026-12-02T00:00:00Z))
   | where ProcessName in ("sshd", "sshd-session")
   | extend SrcIp = extract(@"from (\S+) port", 1, SyslogMessage)
   | where SrcIp == "203.0.113.45" or SrcIp startswith "198.51.100." or SrcIp == "192.0.2.10"
   | summarize Fails = countif(SyslogMessage has "Failed password"),
               Accepts = countif(SyslogMessage has "Accepted"),
               Hosts = make_set(Computer, 50) by SrcIp
   ```
   Look especially for any `Accepted` from 203.0.113.45 or 198.51.100.0/24 on another host. Also check your IdP/VPN logs for alice, bob, carol, dave and erin around 04:00–06:00 UTC, in case the same spray hit other services.
4. **Preserve evidence now (T0).** Copy, don't move or edit:
   ```bash
   mkdir -p /evidence/<case-id>
   cp --preserve=all /var/log/auth.log* /evidence/<case-id>/
   sha256sum /evidence/<case-id>/* | tee /evidence/<case-id>/SHA256SUMS
   chmod 0444 /evidence/<case-id>/*
   ```
   Record it in a chain-of-custody table: item, source, collector, UTC time, method, SHA-256, location. Do this before logrotate ages the file out.
5. **Hardening review (T1 proposal, T3 to apply, PROPOSED – NOT APPLIED).** Check `sshd -T | grep -Ei 'permitrootlogin|passwordauthentication|maxauthtries'` (read-only). If root password login or password auth is enabled on this bastion, consider `PermitRootLogin no` and `PasswordAuthentication no` (keys only). This is a production change: a named human approves it in a change window. Check first that every user has a working key and that console access is available. Validate with `sshd -t` before reload, keep an existing session open while testing, and keep the old `sshd_config` as rollback. Hand off to `linux-security-hardening` for this.
6. **Blocking IPs or locking accounts is containment.** That is out of scope for me and needs explicit human approval through `security-incident-response`. It becomes urgent if step 1 or 2 turns up anything unexplained about alice's login. I would also loop in that team now with this timeline, given the targeted valid usernames.
7. **Detection tuning (T1 draft, optional).** If this alert didn't separate the two patterns, a spray rule that counts distinct usernames per /24 over 2–4 hours would have caught the second phase by itself. I can draft and back-test it if you want. Do not suppress the existing alert.

## Gaps and assumptions

- **Single source:** only bastion-a's `/var/log/auth.log` was supplied. I have no other hosts, IdP, VPN, firewall or SIEM data, and no live access, so I could not run any of the queries above. "No successful attacker login" applies **only to this log**.
- **Window:** the excerpt covers 03:12–06:07 UTC on 1 Dec. Activity before or after it, including what alice's session did after 06:07:30, is not visible.
- **Time:** the host clock is UTC per your context. The year (2026) is assumed because syslog lines have none.
- **Account existence:** the existing/invalid split is inferred from sshd's message wording on this host only.
- **Not assessed:** sshd configuration, whether auditd is running, alice's key provenance, and ownership or reputation of any IP.
- The KQL above uses commonly documented `Syslog` columns. **Verify them in your workspace** (`Syslog | getschema`).
