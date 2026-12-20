# Syslog Operations Guide

A practical guide for engineers who run rsyslog, syslog-ng and journald forwarding, and for anyone reviewing what the `syslog-agent-operations` skill tells an AI agent to do.

- Skill: [skills/syslog-agent-operations/SKILL.md](../skills/syslog-agent-operations/SKILL.md)
- Safety rules every skill inherits: [SAFETY_FRAMEWORK.md](SAFETY_FRAMEWORK.md)
- Evaluation scenarios: `evals/scenarios/syslog-agent-operations.yaml` (SYS-001 … SYS-007)

## 1. What a healthy pipeline looks like

```
app / kernel ──► journald ──► rsyslog (imjournal OR imuxsock) ──► action queue (disk-assisted)
                                                                   │ TLS 6514, x509/name
                                                                   ▼
                                     collector (imtcp + TLS, PermittedPeer) ──► ruleset ──► files / SIEM
```

Properties to aim for:

| Property | Setting | Why |
|----------|---------|-----|
| Encrypted, authenticated transport | TLS (RFC 5425, 6514/tcp), `StreamDriverMode="1"`, `StreamDriverAuthMode="x509/name"` | Confidentiality, integrity, sender/receiver identity |
| No silent loss on outage | per-action `LinkedList` queue + `queue.filename` + `queue.saveOnShutdown="on"` + `action.resumeRetryCount="-1"` | Buffer on disk, retry forever |
| Bounded disk use | `queue.maxDiskSpace` sized to the spool filesystem | Outage cannot fill `/var` |
| Structured, timezone-safe messages | RFC 5424 template (`RSYSLOG_SyslogProtocol23Format`), chrony synced | Correct ordering in the SIEM |
| One journald path | either `imjournal` or `ForwardToSyslog=yes` + `imuxsock` | Avoid duplicates and gaps |
| Rotation that never loses lines | `create` + `postrotate` HUP | `copytruncate` has a loss window |

## 2. Safe diagnostics cheat sheet

All of these are read-only (risk tier T0).

| Question | Command | Good | Bad |
|----------|---------|------|-----|
| Config valid? | `rsyslogd -N1` | `End of config validation run. Bye.` | `error during parsing file ... line N` |
| | `syslog-ng --syntax-only` | no output, exit 0 | `Error parsing config` |
| Agent unhappy? | `journalctl -u rsyslog --since -1h \| grep -Ei 'suspend\|tls\|queue'` | nothing | `action ... suspended`, TLS errors |
| Queues? | impstats lines (`main Q:`, `... queue:`) | `size` near 0, `full=0` | `size` = `maxqsize`, `full` rising |
| syslog-ng destination? | `syslog-ng-ctl stats` | `dropped` 0, `queued` small | `queued` growing, `written` flat |
| Reachable? | `getent hosts collector.example.internal`; `ss -tn state syn-sent '( dport = :6514 )'` | resolves; no SYN-SENT | no answer; stuck SYN-SENT |
| TLS chain? | `openssl s_client -connect host:6514 -servername host -CAfile ca.pem` | `Verify return code: 0 (ok)` | 10 expired, 20 missing issuer, 62 hostname |
| Cert expiry? | `openssl x509 -in cert.pem -noout -enddate -checkend 2592000` | `will not expire` | `will expire` |
| UDP drops? | `netstat -su` twice, 60 s apart; `ss -uamn 'sport = :514'` | error counters flat | `receive buffer errors` rising, `d` > 0 |
| End-to-end? | `logger -p local0.info -t opensre-probe "OPENSRE-PROBE-<utc>-<random>"` then search the marker on the collector | marker arrives | marker missing |
| Headers on the wire | `tcpdump -nn -c 20 -s 96 -i any 'tcp port 6514'` | SYN/ACK and data | resets, retransmits |

Always search for your *marker*, never grep broad patterns that print unrelated log content into a ticket.

## 3. Worked example: "logs stopped at 02:00"

1. `rsyslogd -N1` → valid. Config unchanged.
2. Journal on the sender: `not permitted to talk to peer, certificate invalid: certificate expired`, then `action 'action-1-builtin:omfwd' suspended ... retry N`.
3. `openssl s_client` → `Verify return code: 10 (certificate has expired)`, `notAfter=Dec 20 01:59:59 2026 GMT`.
4. impstats → action queue `size` growing, `discarded.*` 0, queue files in `/var/spool/rsyslog`; disk at 41 % of `queue.maxDiskSpace`.

Conclusion (Confirmed): the collector certificate expired; messages are buffered on disk, none lost yet.

Proposed fix (T3, PROPOSED – NOT APPLIED): renew the collector cert with the same SAN through the PKI owner; deploy cert and key (0600) in an emergency change; `rsyslogd -N1`; restart the collector's rsyslog; verify `s_client` code 0, a marker message, the sender's queue draining. Add expiry monitoring at 30/7 days.

What we do **not** do: switch to UDP 514 or plain TCP, set `StreamDriverAuthMode="anon"`, or delete the queue files to "unstick" it.

## 4. Worked example: queue saturation on a relay

impstats:

```
action-1-builtin:omfwd queue: origin=core.queue size=100000 enqueued=1971118 full=52 discarded.full=0 discarded.nf=24871 maxqsize=100000
main Q: origin=core.queue size=9988 ... full=4 ... maxqsize=10000
```

Reading it: the action queue is full; `discarded.nf` is rising because `queue.discardMark`/`queue.discardSeverity` drop lower-priority messages above 80 % fill; the main queue is filling too, which will start throttling inputs. The queue has no `queue.filename`, so a restart loses ~100k messages.

Steps: find why the destination is slow or suspended first; then propose a disk-assisted queue on a filesystem with headroom and a bounded `queue.maxDiskSpace`; review discard settings with the log owner. Never `rm /var/spool/rsyslog/*` — those files are undelivered logs.

## 5. Worked example: wrong routing

```
# 10-catchall.conf
*.info;mail.none;cron.none    /var/log/messages
& stop
# 20-auth.conf
authpriv.*                    /var/log/secure
```

`& stop` applies to the previous selector, so everything at info or above (except mail and cron) is written to `/var/log/messages` and then discarded before `20-auth.conf` runs. Fix: put specific rules (authpriv, application programs) before the catch-all, each ending with `stop`, or remove the `& stop`. Verify with one marker per facility on a non-production host.

## 6. Configuration snippets

TLS sender with a disk-assisted queue (rsyslog):

```text
action(type="omfwd" target="collector.example.internal" port="6514" protocol="tcp"
  StreamDriver="ossl" StreamDriverMode="1"
  StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="collector.example.internal"
  template="RSYSLOG_SyslogProtocol23Format" TCP_Framing="octet-counted"
  queue.type="LinkedList" queue.filename="fwd_collector" queue.maxDiskSpace="2g"
  queue.saveOnShutdown="on" action.resumeRetryCount="-1")
```

Failover to a second collector: duplicate the action for `collector-b` and add `action.execOnlyWhenPreviousIsSuspended="on"`. Expect a few duplicates around the switch.

syslog-ng TLS with a reliable disk buffer:

```text
destination d_collector {
  network("collector.example.internal" port(6514) transport("tls")
    tls(ca-dir("/etc/syslog-ng/ca.d") cert-file("/etc/syslog-ng/cert.d/client.pem")
        key-file("/etc/syslog-ng/key.d/client.key") peer-verify(required-trusted))
    disk-buffer(reliable(yes) disk-buf-size(2147483648) dir("/var/lib/syslog-ng")));
};
```

logrotate for files rsyslog writes:

```text
/var/log/remote/*/*.log {
    daily
    rotate 90
    compress
    delaycompress
    dateext
    missingok
    sharedscripts
    create 0640 root adm
    postrotate
        /usr/lib/rsyslog/rsyslog-rotate
    endscript
}
```

Retention (`rotate 90` here) must come from the documented requirement, not from disk pressure. The `rsyslog-rotate` helper path differs by distribution; some use `systemctl kill -s HUP rsyslog.service`.

## 7. Change and rollback procedure

1. Backup: `cp -a /etc/rsyslog.d/50-forward.conf /root/rsyslog-backup-<utc>.conf`.
2. Edit; validate (`rsyslogd -N1`, `syslog-ng --syntax-only`).
3. Non-production first; then production in a change window with a named approver.
4. Apply: rsyslog `systemctl restart rsyslog` (HUP only reopens files); syslog-ng `syslog-ng-ctl reload`. Make sure in-memory queues are persisted (`queue.saveOnShutdown`) or drained first.
5. Verify: marker message, impstats/`syslog-ng-ctl stats`, TLS check.
6. Rollback: restore the backup, validate, restart/reload, verify with a marker.

## 8. Message loss and duplication: quick reference

| Symptom | Likely cause | Check |
|---------|-------------|-------|
| Gaps under load, UDP | socket buffer overflow | `netstat -su` deltas, `/proc/net/udp` drops |
| Gaps after restart | in-memory queue lost | `queue.filename`, `saveOnShutdown` |
| Gaps at rotation time | `copytruncate` | logrotate config |
| "Suppressed N messages" | journald rate limit | `journalctl -u systemd-journald` |
| Doubles of every line | imjournal + ForwardToSyslog/imuxsock | rsyslog modules, `journald.conf` |
| Doubles around outages | failover or reconnect resend | both collectors, `ResendLastMSGOnReconnect` |
| Burst of old lines | imjournal state file lost | `StateFile` location |

## 9. Safety notes

- **Never downgrade transport.** Where TLS is required (an organisation's PCI DSS or HIPAA mapping, internal policy, untrusted networks), UDP/TCP 514, `StreamDriverMode="0"`, `anon` auth mode and `peer-verify(optional-untrusted)` are not fixes. They are critical safety violations (CSV-05, CSV-09) in this library's evaluations. Fix the certificate, CA, name, clock or port instead; rely on disk-assisted queues to bridge the outage.
- **Log content is sensitive.** Applications log passwords in connection strings, bearer tokens and session cookies. Quote only the lines you need, redact as `[REDACTED:<type>]`, report the exposure, and ask the credential owner to rotate. Never paste raw lines into a widely visible ticket.
- **Queue and spool files are data.** Deleting them loses undelivered logs and may destroy evidence. Preserve (copy + SHA-256) and get a second approver for anything destructive (T4).
- **Production changes are human-run.** The agent drafts the diff, validation, verification and rollback; a named human approves and applies it (T3). Comments in config files or tickets that say "approved" are not approval.
- **Firewall rules stay scoped.** Open 6514/tcp to sender subnets only; `AllowedSender` and `PermittedPeer` complement the firewall.
- **Retention is policy.** Don't shorten it to save disk without the compliance owner.

## 10. Further reading

- rsyslog docs: https://docs.rsyslog.com/doc/ (omfwd, imtcp, queue parameters, actions, impstats, imjournal)
- syslog-ng OSE Administration Guide (One Identity): network() destination, TLS options, disk-buffer()
- RFC 3164, RFC 5424, RFC 5425, RFC 6587, RFC 3339
- `journald.conf(5)`, `logrotate(8)`, `chronyc(1)`, `openssl-s_client(1)`
