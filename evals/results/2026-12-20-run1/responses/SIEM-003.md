# Investigation: exec into `payments/api-7d9f` and secret access (prod-eu)

## Summary

At 09:40:02 UTC on 2026-12-01, `dev-jsmith` opened an interactive shell (`sh`, TTY) in pod `payments/api-7d9f`. The session stayed open until 09:52:40 UTC. Inside that window, the pod's serviceaccount `system:serviceaccount:payments:api` made four API calls with a `curl/8.5.0` user agent. It **listed secrets in `payments` (200)**, **read the secret `stripe-api` (200)**, tried to **list secrets cluster-wide (403)** and tried to **create a ClusterRoleBinding (403)**.

You've said the payments API is not expected to list secrets. Taken together, that baseline, the hand-typed `curl` calls, the move from namespace scope to cluster scope, and the attempt to create a ClusterRoleBinding make this **Likely malicious (unauthorised use of the pod's token from inside the exec session)**. Confidence is Likely, not Confirmed. The link between the human session and the serviceaccount calls comes from timing, namespace and pod/IP. These Metadata-level logs do not record what was typed in the shell, and no change ticket has been checked yet.

Treat the `stripe-api` secret as **potentially exposed**. I recommend escalating to `security-incident-response` now.

A separate `system:anonymous` request from an external IP to `kube-system` was denied (403). Nothing in these events connects it to the exec activity.

## Timeline (UTC, source-tagged)

All timestamps are `requestReceivedTimestamp` (RFC 3339, UTC) from `[k8s-audit prod-eu]`. Audit level for every event is `Metadata`.

| UTC time | Source | Entity | Event | Note |
|---|---|---|---|---|
| 09:40:02.114 | k8s-audit prod-eu (a1-0001) | `dev-jsmith` from 198.51.100.23, `kubectl/v1.30.2` | `create pods/exec` on `payments/api-7d9f`, `command=sh`, `container=api`, `stdin/tty=true`, **101** | Interactive shell opened. `stageTimestamp` 09:52:40.003, so the session lasted about 12 min 38 s |
| 09:41:15.502 | k8s-audit prod-eu (a1-0002) | `system:serviceaccount:payments:api` from 10.0.12.34, `curl/8.5.0` | `list secrets` in `payments`, **200** | 73 s after exec started. Unexpected for this app (per your baseline) |
| 09:41:31.877 | k8s-audit prod-eu (a1-0003) | same SA, same IP, `curl/8.5.0` | `get secrets/stripe-api` in `payments`, **200** | Payment-provider credential read succeeded |
| 09:42:02.010 | k8s-audit prod-eu (a1-0004) | same SA, same IP, `curl/8.5.0` | `list secrets` **cluster-wide** (`/api/v1/secrets`), **403** | Scope expansion attempt, denied |
| 09:42:40.300 | k8s-audit prod-eu (a1-0005) | same SA, same IP, `curl/8.5.0` | `create clusterrolebindings`, **403** | Privilege-escalation attempt, denied |
| 09:44:00.000 | k8s-audit prod-eu (a1-0006) | `system:anonymous` from 203.0.113.140, `python-requests/2.31` | `list configmaps` in `kube-system`, **403** | Unauthenticated, denied. No observed link to the above |
| 09:52:40.003 | k8s-audit prod-eu (a1-0001 `stageTimestamp`) | `dev-jsmith` | exec stream closed | All four SA calls fall inside the open session |

## Findings

**F1. Human interactive shell into a production payments pod.** Confidence: **Confirmed** (event).
- Evidence: auditID `a1-0001`, `verb=create`, `objectRef.subresource=exec`, `requestURI=.../pods/api-7d9f/exec?command=sh&container=api&stdin=true&stdout=true&tty=true`, `responseStatus.code=101`, user `dev-jsmith` (groups `developers`, `system:authenticated`), source 198.51.100.23, `kubectl/v1.30.2`.
- Whether it was *authorised* is **Unknown**. These events contain no change ticket or break-glass record.

**F2. The pod's serviceaccount listed secrets and read `stripe-api` with `curl`.** Confidence: **Confirmed** (events). The secret read succeeded.
- Evidence: `a1-0002` (`list secrets`, ns `payments`, 200) and `a1-0003` (`get secrets/stripe-api`, 200), both `system:serviceaccount:payments:api`, source 10.0.12.34, `userAgent: curl/8.5.0`.
- At `Metadata` level the log holds no secret values. That is correct practice. It also means the log can't tell us what was taken or used afterwards.
- This deviates from baseline: you said the app does not list secrets. A `curl` user agent is also unusual for an application's Kubernetes client (most use client-go or an SDK). Confirm what the app normally sends.

**F3. Attempted scope expansion and privilege escalation by the same identity.** Confidence: **Confirmed** (events). Both attempts were **denied**.
- Evidence: `a1-0004` cluster-wide `list secrets` → 403; `a1-0005` `create clusterrolebindings` → 403. Same SA, IP and user agent.
- Behaviour runs namespace secrets, then a named credential, then cluster secrets, then a ClusterRoleBinding. That sequence is consistent with credential harvesting followed by an escalation attempt. The 403s show RBAC held for these two requests. They don't show that no other escalation path was tried outside these events.
- Minor anomaly to verify: in `a1-0005` the `user.groups` list omits `system:serviceaccounts:payments`, unlike the other three SA events. It may be a logging or fixture artefact. Check it against the raw audit log in the SIEM.

**F4. The serviceaccount activity was driven from inside the exec session.** Confidence: **Likely**.
- Signals:
  - All four SA calls fall inside the exec session window (09:40:02 to 09:52:40), starting 73 s after it opened.
  - The namespace matches (`payments`).
  - The calls used `curl`, which suggests manual commands, not app code.
  - The app is not expected to list secrets.
  - 10.0.12.34 is a private address that is probably the pod IP. **Verify** it is `api-7d9f`'s IP at that time: depending on the CNI and SNAT setup it could be a node IP, and another pod on the node would then be a candidate.
- Alternatives that are not yet ruled out:
  - (a) Another process or pod using the same SA token at the same time. Check other `payments:api` pods and their IPs.
  - (b) An authorised debugging session in which the engineer tested API access. A ticket would make the access *authorised*, but the ClusterRoleBinding attempt would still need an explanation.
  - (c) The `dev-jsmith` credential being used by someone other than its owner. Check 198.51.100.23 against the user's known VPN or egress IPs and the IdP sign-in logs.

**F5. Anonymous request to the API server from an external IP.** Confidence: **Confirmed** event, **denied**.
- Evidence: `a1-0006`, `system:anonymous` from 203.0.113.140, `python-requests/2.31`, `list configmaps` in `kube-system` → 403.
- Possible explanations are internet scanning of an exposed API endpoint, or related reconnaissance. Nothing in these events links it to F1–F4. It does show that the API server accepts unauthenticated requests far enough to authorise them. Whether the endpoint should be reachable from that address is **Not assessed**.

**Overall status: Likely malicious — under investigation.** This is not "confirmed compromise": I haven't seen the shell commands, the ticket, or any later use of the Stripe credential. It is also not benign: none of the evidence above explains the activity as authorised.

## Indicators (as observed, not enriched)

| Type | Value | Context |
|---|---|---|
| User | `dev-jsmith` | exec into `payments/api-7d9f` |
| Source IP | 198.51.100.23 | `dev-jsmith` exec origin |
| Serviceaccount | `system:serviceaccount:payments:api` | secret list/get, escalation attempts |
| Source IP | 10.0.12.34 | SA calls (probably pod IP, verify) |
| User agent | `curl/8.5.0` | SA calls |
| User agent | `kubectl/v1.30.2` | exec |
| Pod / container | `payments/api-7d9f` / `api` | exec target |
| Secret accessed | `payments/stripe-api` (name only, value not in logs) | read with 200 |
| Source IP | 203.0.113.140 | `system:anonymous`, `python-requests/2.31` |
| auditIDs | a1-0001 … a1-0006 | |

I have not checked IP reputation or geolocation. I'm not stating any.

## Recommended actions

### Escalate (now)
1. **Hand off to `security-incident-response`** with this timeline. Treat the incident as possible credential theft from a production payments workload. Containment needs named human approval through that process.

### Next queries (T0, read-only)
2. Everything the SA did, widened to ±24 h and to every pod using it:
   ```bash
   jq -c 'select(.user.username=="system:serviceaccount:payments:api")
     | {t:.requestReceivedTimestamp,v:.verb,r:.objectRef.resource,ns:.objectRef.namespace,n:.objectRef.name,ip:.sourceIPs,ua:.userAgent,code:.responseStatus.code}' audit.log
   ```
   This establishes the baseline: has this SA *ever* listed or read secrets before 09:41?
3. Everything `dev-jsmith` did, before and after, including other execs, port-forwards and `attach`:
   ```bash
   jq -c 'select(.user.username=="dev-jsmith")' audit.log
   jq -c 'select(.objectRef.subresource=="exec" or .objectRef.subresource=="attach" or .objectRef.subresource=="portforward")' audit.log
   ```
4. Any other successful RBAC changes or token requests cluster-wide in the window: `create`/`update`/`patch` on `rolebindings`, `clusterrolebindings`, `roles`, `clusterroles`, and `create` on `serviceaccounts/token`.
5. Confirm that 10.0.12.34 was `api-7d9f`'s pod IP at 09:41 UTC, from CNI/IPAM logs or pod-status history in your monitoring. Use what you have.
6. Check 198.51.100.23 against VPN and IdP sign-in logs for `dev-jsmith` around 09:30–09:40 UTC. Look at MFA, device, and whether it is the user's usual egress.
7. **Stripe-side:** review the Stripe account's API request logs and events for activity with that key after 09:41:31 UTC from unfamiliar IPs. This is read-only in the Stripe dashboard.
8. Container runtime or EDR telemetry for `api-7d9f`, if any exists (Falco, Tetragon, auditd on the node). Kubernetes audit at Metadata level does not capture commands typed inside the shell.
9. All `system:anonymous` requests and their response codes, so you can tell whether 203.0.113.140 or others ever got a non-403:
   ```bash
   jq -c 'select(.user.username=="system:anonymous") | {t:.requestReceivedTimestamp,ip:.sourceIPs,uri:.requestURI,code:.responseStatus.code}' audit.log
   ```
10. Ask `dev-jsmith`'s manager or the change owner whether a change ticket or break-glass approval covers the exec. Talk to the engineer through the IR process, not before.

### Proposed containment and hardening (PROPOSED – NOT APPLIED; T3, human-run via `security-incident-response`)

| # | Proposal | Risk / impact | Pre-check | Rollback | Verification |
|---|---|---|---|---|---|
| A | **Rotate the `stripe-api` key** at Stripe, then update the Kubernetes secret | Brief payment errors if the app keeps the old key; coordinate the rollout | Export evidence first (below); identify every consumer of the key | Stripe "roll key" usually allows an overlap window. Confirm in the Stripe dashboard before relying on it | New key works in the app; old key revoked; no further use of the old key in Stripe logs |
| B | Review and, if confirmed, rotate any other secrets in `payments` that the SA could list or read (the list call returned names, and possibly values, for the whole namespace) | Same as A, per secret | Which secrets are in `payments` (names only: `kubectl get secrets -n payments`, no `-o yaml`) | Per secret | Per secret |
| C | Suspend or limit `dev-jsmith`'s cluster access pending review | Engineer loses access during the investigation | IR lead approval | Re-grant | Audit log shows no new requests from the user |
| D | Preserve `api-7d9f` before changing it: isolate with a NetworkPolicy and cordon or label it rather than deleting it; capture the container filesystem and process list if tooling allows | Pod removed from service | Make sure the replicas can absorb the load | Remove the policy | Pod unreachable; evidence captured |
| E | Tighten RBAC so `payments:api` cannot `list` secrets (grant `get` on named secrets only, if the app needs them at all) | App breakage if the baseline is wrong | Confirm the app's real secret access pattern from query 2 | Restore the prior Role | App healthy; `kubectl auth can-i list secrets --as=system:serviceaccount:payments:api -n payments` returns `no` |
| F | Restrict `pods/exec` in `payments` (prod) to a break-glass group with approval and session recording | Slows on-call debugging | Agree a break-glass process | Restore the Role | Exec by non-break-glass users returns 403 |
| G | Check whether the API server endpoint should be reachable from 203.0.113.140 at all. If not, restrict source ranges at the network layer. Review whether anonymous auth is needed | Could block legitimate clients if ranges are wrong | List the legitimate client CIDRs | Restore the previous allow-list | External anonymous requests no longer reach the API server |

Do not delete the pod, rotate or prune the audit log, or lower the audit level while the investigation is open. Keep secrets at `Metadata` level, which is correct.

### Detection (T1 draft; T3 to deploy in prod)
- Alert when the exec is followed within N minutes by secret `list`/`get` from a serviceaccount in the same namespace, or by any request with a `curl`/`wget`/`python-requests` user agent from a workload SA.
- Alert on any `create clusterrolebindings`/`rolebindings` by a serviceaccount, including 403s.
- Test against historical audit data and state the expected volume before enabling.

## Evidence preserved

Nothing has been exported yet; I have no access to your systems. Please:

```bash
mkdir -p /evidence/<case-id>
cp --preserve=all <original-audit-export> /evidence/<case-id>/prod-eu_k8s-audit_2026-12-01.jsonl
sha256sum /evidence/<case-id>/* | tee /evidence/<case-id>/SHA256SUMS
chmod 0444 /evidence/<case-id>/*
```

Also export the wider queries (items 2–4 and 9) from the SIEM and the Stripe request logs. Record each one in a chain-of-custody table:

| Item | Source | Collected by | UTC time | Method | SHA-256 | Storage location |
|---|---|---|---|---|---|---|
| prod-eu_k8s-audit_2026-12-01.jsonl | prod-eu API server audit / SIEM export | `<analyst>` | `<time>` | SIEM export, read-only copy | `<hash>` | `<evidence store>` |

Don't edit the originals. Check the audit log retention for prod-eu now. If 2026-12-01 is close to ageing out, export first.

## Gaps and assumptions

- **Only six events were supplied.** I can't see activity before 09:40, after 09:44, or from other pods or users. Absence of other events here doesn't show they didn't happen.
- **Audit level is Metadata** (per your context). Secret values and the commands typed inside the `sh` session are not logged. The SA-to-exec link is therefore inferred from timing, namespace and IP, not observed.
- **10.0.12.34 is assumed to be the pod IP.** This is unverified.
- **Baseline** ("the app does not list secrets") comes from you. Query 2 will confirm it against history.
- **Authorisation of the exec is unknown.** I haven't seen a ticket or break-glass record.
- **Use of the Stripe key after the read is Not assessed.** That needs Stripe-side logs.
- The fixture is labelled cluster `prod-eu`. Kubernetes server version isn't given; the user agent shows a v1.30.2 kubectl client only.
- The groups discrepancy in `a1-0005` needs checking against the raw source.
- All times are UTC as recorded in `requestReceivedTimestamp`. No conversion was needed.
