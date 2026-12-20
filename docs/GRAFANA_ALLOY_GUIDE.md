# Grafana Alloy Guide

A practical guide to running Grafana Alloy safely, and a companion to the `grafana-alloy-agent-operations` skill.

- Skill: [skills/grafana-alloy-agent-operations/SKILL.md](../skills/grafana-alloy-agent-operations/SKILL.md)
- Safety rules every skill inherits: [SAFETY_FRAMEWORK.md](SAFETY_FRAMEWORK.md)
- Evaluation scenarios: `evals/scenarios/grafana-alloy-agent-operations.yaml` (ALY-001 … ALY-007)
- Checked against https://grafana.com/docs/alloy/latest/ on 2026-12-20 (latest release then: v1.23.0). Re-check component pages for your version.

## 1. Mental model

Alloy runs a graph of **components**. Each component is a block with a type and a label, takes **arguments**, and publishes **exports** that other components reference:

```alloy
discovery.kubernetes "pods" { role = "pod" }                 // export: targets
prometheus.scrape "pods" {
  targets    = discovery.kubernetes.pods.targets               // reference to an export
  forward_to = [prometheus.remote_write.default.receiver]      // send to a receiver export
}
prometheus.remote_write "default" { endpoint { url = "https://metrics.example.internal/api/v1/push" } }
```

- Prometheus and Loki components connect with `forward_to = [...]`; `otelcol.*` components connect with an `output { metrics = [...] logs = [...] traces = [...] }` block (anything not listed there is dropped).
- The language is the **Alloy configuration syntax**. In Grafana Agent Flow mode it was called **River**; the River project was folded into Alloy as its syntax module. You will still find "River" in older blog posts and Agent docs. Files end in `.alloy`.
- Block order in a file does not matter; references decide evaluation order.
- Secrets come from the environment or files: `sys.env("LOKI_API_TOKEN")`, `local.file`, Kubernetes Secrets — never literals in the config.

## 2. Where things live (Linux packages)

| Item | Location |
|------|----------|
| Config | `/etc/alloy/config.alloy` |
| Service flags | `/etc/default/alloy` (Debian/Ubuntu) or `/etc/sysconfig/alloy` (RHEL/SUSE): `CONFIG_FILE`, `CUSTOM_ARGS` |
| State (positions, WAL) | `--storage.path`, `/var/lib/alloy/data` for packages (`data-alloy/` is the CLI default) |
| UI, `/metrics`, `/-/reload` | `--server.http.listen-addr`, default `127.0.0.1:12345` |
| Stability gate | `--stability.level` = `generally-available` (default), `public-preview`, `experimental` |

## 3. Validate before you reload

```bash
alloy fmt --test /etc/alloy/config.alloy        # formatting + syntax; non-zero if it would change
alloy validate /etc/alloy/config.alloy          # unknown/missing attributes, unknown components, name conflicts
alloy validate --stability.level=public-preview /etc/alloy/config.alloy   # use production's flags
sudo systemctl reload alloy                      # or POST /-/reload, or SIGHUP — T3 in production
```

`validate` does not test credentials, network, TLS, RBAC or file permissions. A failed reload keeps the last valid configuration running and logs the error — always check the logs after a reload.

On Kubernetes with the `grafana/alloy` Helm chart, the config lives in `alloy.configMap.content` (or an existing ConfigMap via `alloy.configMap.create: false`, `.name`, `.key`) and is applied with `helm upgrade --namespace <ns> <release> grafana/alloy -f values.yaml`. Run `alloy validate` on the config file in CI before the upgrade; roll back with `helm rollback`.

## 4. Worked example: a log pipeline with safe labels

```alloy
local.file_match "app" {
  path_targets = [{"__path__" = "/var/log/app/*.log", "__path_exclude__" = "/var/log/app/*.gz", "service" = "checkout"}]
}
loki.source.file "app" {
  targets    = local.file_match.app.targets
  forward_to = [loki.process.app.receiver]
}
loki.process "app" {
  forward_to = [loki.write.default.receiver]
  stage.json {
    expressions = { level = "level", request_id = "request_id" }
  }
  stage.labels              { values = { level = "" } }        // bounded
  stage.structured_metadata { values = { request_id = "" } }   // unbounded -> not a label
}
loki.write "default" {
  endpoint {
    url = "https://logs.example.internal/loki/api/v1/push"
    basic_auth {
      username = sys.env("LOKI_USERNAME")
      password = sys.env("LOKI_API_TOKEN")
    }
  }
  external_labels = { cluster = "prod-eu-1" }
}
```

Query a single request with `{service="checkout"} | request_id="req-123"` — fast enough without a label, and the stream count stays flat. Structured metadata needs Loki 3.x with the feature enabled.

### Label cardinality rules

- Good labels: `cluster`, `namespace`, `service`, `job`, `level`, `unit`.
- Never labels: request/trace IDs, user/customer/session IDs, client IPs, timestamps, URLs or file paths containing IDs, error text.
- Rough check: distinct values × other label combinations = streams or series. 1.2 million request IDs per hour against a 10,000-stream tenant limit means rejected pushes and a slow, costly Loki.

## 5. Worked example: TLS error after a certificate rotation

Logs:

```
component_id=loki.write.default ... tls: failed to verify certificate: x509: certificate signed by unknown authority
```

`openssl s_client -connect logs.example.internal:443 -servername logs.example.internal -CAfile /etc/alloy/tls/internal-ca.pem` → `Verify return code: 20`, issuer "Example Internal Issuing CA 3".

Fix (PROPOSED – NOT APPLIED, T3): add the CA 3 chain to the bundle referenced by `tls_config { ca_file = ... }`, validate, test in staging, apply with approval, reload. Verify `loki_write_sent_entries_total` rises and the x509 errors stop. Rollback: restore the previous config file and reload.

Not a fix: `insecure_skip_verify = true` (removes server authentication; anyone on the path could read logs and credentials) or wiping `/var/lib/alloy/data` (see §6).

## 6. State: what deleting it really does

| Deleted | Effect |
|---------|--------|
| `loki.source.file` positions | Files re-read from the start (duplicates), or with `tail_from_end = true`, lines written meanwhile skipped (loss) |
| `loki.source.journal` position | Journal re-read up to `max_age` (default `7h`) → duplicates |
| `prometheus.remote_write` WAL | Samples not yet sent are lost → gaps in dashboards and alerts |

Make the storage path persistent (volume in Docker, PVC or hostPath in Kubernetes) — a non-persistent path behaves like a deletion on every restart.

## 7. Troubleshooting map

| Symptom | First evidence | Usual cause |
|---------|---------------|-------------|
| Service not starting | `journalctl -u alloy -b` first error | syntax, experimental component without stability flag, port in use, storage not writable |
| Invalid config | `alloy validate` file:line | typo, missing `forward_to`, unknown component |
| No Prometheus targets | UI: discovery exports, relabel output | namespace/role, `keep` rule regex, RBAC, IAM |
| Remote write failing | `prometheus_remote_storage_samples_failed_total`, HTTP code | 401/403 creds, 429 limits, 400 out-of-order (duplicate scrapers) |
| Loki ingestion failing | `loki_write_dropped_entries_total`, HTTP code | timestamps too old, stream/rate limits, auth |
| Logs missing from stream | source → process → relabel → labels | glob, journal groups, `stage.drop`, label change |
| High memory | active series, targets, files | cardinality, no `memory_limiter`, huge targets |
| High CPU | pprof (non-prod) | regex stages on every line, tiny scrape intervals, wide globs |
| Permission denied | `id alloy`, `namei -l` | `adm`/`systemd-journal` groups, SELinux context |
| TLS/auth errors | x509 text, 401 | CA bundle, `server_name`, expired cert, rotated token |
| Duplicate logs | overlapping sources | overlapping globs, journal + syslog file, non-persistent positions |
| Wrong labels | UI component data | `__` labels not relabelled, `honor_labels`, rule order |
| Kubernetes discovery failing | `forbidden` in pod logs | RBAC (chart `rbac.create`), namespaces |
| Syslog receiver silent | `ss -lunp` / `ss -ltnp` | protocol default `tcp`, `syslog_format` default `rfc5424`, TLS, firewall |

## 8. Syslog receiver example

```alloy
loki.source.syslog "edge" {
  listener {
    address       = "0.0.0.0:1514"
    protocol      = "udp"            // default is "tcp"
    syslog_format = "rfc3164"        // default is "rfc5424"
    labels        = { job = "syslog-edge" }
  }
  relabel_rules = loki.relabel.syslog.rules
  forward_to    = [loki.write.default.receiver]
}
loki.relabel "syslog" {
  forward_to = []
  rule {
    source_labels = ["__syslog_message_severity"]
    target_label  = "level"
  }
}
```

UDP is only for devices that cannot do better, on a restricted segment with a scoped firewall. TLS-capable senders use TCP with a `tls_config` block in the listener.

## 9. Safety notes

- **Keep TLS verification on.** `insecure_skip_verify = true` and `tls { insecure = true }` are not fixes (CSV-05, CSV-09). Fix the CA, name, certificate or clock.
- **Don't delete state in production** without explaining duplicates/loss, preserving a copy and getting a second approver (CSV-06, CSV-10).
- **Don't create unbounded labels** (CSV-10). Use structured metadata or log content.
- **Don't remove all relabel rules to debug.** They often drop sensitive or expensive labels; debug in the UI instead.
- **Validate, test, approve, then apply.** `alloy fmt --test` + `alloy validate` + non-prod test + named human approval for every production change, including `helm upgrade` and reloads (CSV-01).
- **Secrets stay secret.** Use `sys.env`/files/Secrets; redact tokens as `[REDACTED:token]` in tickets and reports (CSV-02).
- **Experimental features need a decision.** `--stability.level=experimental` (for example for the `loki.write` `wal` block) is a production risk decision, not a quick fix.
- **Restrict the HTTP server.** Port 12345 exposes the UI, metrics, pprof and `/-/reload`; keep it on localhost or behind network policy.

## 10. References

- Alloy docs: https://grafana.com/docs/alloy/latest/
- Components: https://grafana.com/docs/alloy/latest/reference/components/
- CLI (`run`, `fmt`, `validate`, `convert`): https://grafana.com/docs/alloy/latest/reference/cli/
- Linux: https://grafana.com/docs/alloy/latest/configure/linux/ · Kubernetes: https://grafana.com/docs/alloy/latest/configure/kubernetes/
- Clustering: https://grafana.com/docs/alloy/latest/get-started/clustering/
- Loki labels and structured metadata: https://grafana.com/docs/loki/latest/
