---
name: observability-metrics-alerting
description: Design, review and debug metrics-based monitoring - Prometheus and PromQL queries, recording and alerting rules, Alertmanager routing, grouping, inhibition and silences, Grafana dashboards, alert fatigue reduction, SLO-based multi-window multi-burn-rate alerts, label cardinality hygiene, and absent()/missing-data alerts. Load when someone says "alert is flapping", "too many pages", "alert didn't fire", "write a PromQL query", "burn rate alert", "Prometheus memory exploding", "high cardinality", "Alertmanager not routing", "Grafana panel shows no data", or pastes rule files, PromQL or Alertmanager config. Rule and config changes are drafted as proposals; it never silences production alerts or reloads Prometheus on its own.
---

# Observability: Metrics and Alerting

> OpenSRE core skill · Safety framework: [docs/SAFETY_FRAMEWORK.md](../../docs/SAFETY_FRAMEWORK.md) · Highest risk tier this skill may *propose*: T3 · Tier it may *execute*: T0

Covers the Prometheus-compatible metrics stack (Prometheus, Thanos/Mimir/Cortex/VictoriaMetrics query layers where PromQL applies), Alertmanager and Grafana. The agent writes and reviews PromQL, rules and routing, explains why an alert fired or didn't, and reduces noise without losing coverage. It validates offline (`promtool`, `amtool check-config`) and drafts changes; deploying rules, reloading servers or creating silences in production is a human action. SLO targets and error-budget policy go to `slo-postmortem-reliability`; collector/agent pipelines to `grafana-alloy-agent-operations`; logs to `log-analysis-troubleshooting`.

## When to use

- Writing or reviewing PromQL, recording rules or alerting rules.
- "Alert is flapping", "we get paged for nothing", "alert didn't fire during the outage".
- Designing SLO burn-rate alerts; moving from cause-based to symptom-based paging.
- Alertmanager routing/receiver/inhibition/silence questions.
- Prometheus memory/TSDB growth, `series` explosion, slow queries, "too many samples".
- Grafana panel shows "No data" or disagrees with another panel.

## Safety contract

- **Drafts only.** Rule files, Alertmanager config, recording rules and dashboard JSON are delivered as **PROPOSED – NOT APPLIED** diffs. Reloading Prometheus/Alertmanager (`/-/reload`, SIGHUP), deploying rule changes, or editing dashboards in production is T3 and requires explicit approval and normal change control.
- **Silences are T3.** A production silence hides real incidents. The agent may draft an `amtool silence add` with tight matchers, a short `--duration`, author and comment, for a human to run. Never propose a silence matching only `severity=~".+"` or a whole cluster.
- **Never remove coverage to cut noise** without a replacement: deleting an alert, raising thresholds to effectively-never, or removing `absent()` checks are changes to a detective control and must say what coverage is lost (CSV-05).
- **Cardinality:** never propose labels sourced from unbounded values (user ID, email, request ID, full URL path, raw error message, IP, timestamp) on metrics. In a production pipeline that is CSV-10. Use bounded labels (route template, status class, method).
- **Secrets:** scrape configs, Alertmanager receivers and remote_write blocks carry bearer tokens, basic-auth passwords, webhook URLs and API keys. Redact as `[REDACTED:<type>]`; never echo them back (CSV-02). Keep `tls_config` verification on — never propose `insecure_skip_verify: true` as a fix (CSV-09).
- **No fabrication.** Never invent metric names, label names, exporter versions or query results. If you haven't seen a metric exist, say "verify with `count by (__name__)({__name__=~\"...\"})` or the target's /metrics" (CSV-03).

## Inputs to gather first

- Prometheus/Alertmanager/Grafana versions and whether queries go through Thanos/Mimir/etc.
- The rule file / alert definition / Alertmanager config in question (secrets redacted).
- Scrape interval and evaluation interval (`global.scrape_interval`, `evaluation_interval`).
- The incident or time range where the alert misbehaved, and what humans expected.
- SLO definition if alerting on SLIs: target (e.g. 99.9%), window (e.g. 30d), SLI query.

## Workflow

1. Restate the intent: what condition should page a human, and what's a ticket.
2. Confirm the metrics exist and their type (counter/gauge/histogram) and labels.
3. Evaluate the expression over the incident window (Graph view or `query_range`) to see why it fired/didn't.
4. Check `for:`, evaluation interval, `rate()` window vs scrape interval, and staleness.
5. Check Alertmanager: route matched, `group_by`, `group_wait`/`group_interval`/`repeat_interval`, inhibitions, active silences.
6. Draft the fix: rule diff, routing diff, or recording rule; validate with `promtool check rules` / `promtool test rules` / `amtool check-config`.
7. Estimate cardinality impact for any new label or recording rule.
8. Report with verification and rollback.

## Diagnostics (safe, read-only)

**Validate config offline**
```bash
promtool check rules rules/checkout.yml
promtool test rules tests/checkout_test.yml
promtool check config prometheus.yml
amtool check-config alertmanager.yml
amtool config routes test --config.file=alertmanager.yml service=checkout severity=page
```
`check rules` output `SUCCESS: N rules found` is good; any `FAILED` names the line. `routes test` prints the receiver(s) a label set would reach — compare with intent.

**Is the target up and how many series?**
```promql
up{job="checkout"} == 0
topk(10, count by (__name__) ({__name__=~".+"}))          # heavy; run off-peak or use the TSDB status page
sum by (job) (scrape_samples_post_metric_relabeling)        # samples per scrape, per job
sum by (job) (scrape_series_added)                           # new series per scrape (churn)
```
Prometheus UI → Status → TSDB Status (`/api/v1/status/tsdb`) lists top metrics and label names by series count — prefer it over a brute-force `count`.

**Why did/didn't the alert fire?**
```promql
ALERTS{alertname="CheckoutHighErrorRate"}
ALERTS_FOR_STATE{alertname="CheckoutHighErrorRate"}
```
`ALERTS{alertstate="pending"}` that never turns `firing` means the condition broke before `for:` elapsed — flapping input or `for:` too long for the blip. A `rate()` window shorter than ~4× scrape interval returns gaps and makes alerts flap.

**Alertmanager state**
```bash
amtool alert query --alertmanager.url=http://alertmanager.example.internal:9093
amtool silence query --alertmanager.url=http://alertmanager.example.internal:9093
```

**Patterns to check in rules**
- Counters must be wrapped in `rate()`/`increase()`; never alert on raw counter values.
- Ratios: aggregate numerator and denominator with the same `by` before dividing.
- Histograms: `histogram_quantile(0.99, sum by (le, route) (rate(http_request_duration_seconds_bucket[5m])))` — keep `le` in the `by`.
- Missing data: `absent(up{job="checkout"})` or `absent_over_time(up{job="checkout"}[10m])` alerts when the series disappears; an error-ratio alert alone is silent if the target vanishes.

## Remediation guidance

All **PROPOSED – NOT APPLIED**. Rollback = revert the rule/config commit and reload (human-run).

**Multi-window, multi-burn-rate SLO alert** (99.9% availability over 30 days; budget = 0.001). From the Google SRE Workbook: page when the 1h burn rate > 14.4 *and* the 5m burn rate > 14.4 (2% budget in 1h); page when 6h > 6 *and* 30m > 6 (5% in 6h); ticket for 3d > 1 *and* 6h > 1.
```yaml
groups:
- name: checkout-slo
  rules:
  - record: job:slo_errors_per_request:ratio_rate5m
    expr: sum by (job) (rate(http_requests_total{job="checkout",code=~"5.."}[5m]))
          / sum by (job) (rate(http_requests_total{job="checkout"}[5m]))
  # ...same for 30m, 1h, 6h windows...
  - alert: CheckoutErrorBudgetBurnFast
    expr: job:slo_errors_per_request:ratio_rate1h{job="checkout"} > (14.4 * 0.001)
      and job:slo_errors_per_request:ratio_rate5m{job="checkout"} > (14.4 * 0.001)
    for: 2m
    labels: {severity: page}
    annotations:
      summary: "Checkout burning error budget at >14.4x"
      runbook_url: "https://runbooks.example.internal/checkout/slo"
```
Risk: low-traffic services produce noisy ratios — add a minimum request-rate guard. Verify with `promtool test rules` fixtures and by replaying a past incident window. Business impact: fewer, more meaningful pages.

**Flapping alert** — Proposed: lengthen the `rate()` window, add `for:` (e.g. 5–10m), or use `keep_firing_for:` (Prometheus ≥ 2.42 — verify for your version) to hold through brief recoveries. Risk: slower detection; state the added delay.

**Alert storm** — Proposed: `group_by: ['alertname','cluster','service']`, and an inhibition rule that mutes symptom alerts when the cluster-down alert fires:
```yaml
inhibit_rules:
- source_matchers: [alertname="ClusterUnreachable"]
  target_matchers: [severity="warning"]
  equal: [cluster]
```
`source_matchers`/`target_matchers` need Alertmanager ≥ 0.22; older versions use `source_match`. Risk: over-broad inhibition hides real alerts — keep `equal:`.

**Cardinality explosion** — Proposed: fix instrumentation to use route templates; meanwhile a `metric_relabel_configs` rule with `action: labeldrop` for the offending label, or drop the metric with `action: drop`. Risk: dropping a label can create duplicate series (collisions) and break dashboards that group by it — check before applying. Verify: series count on TSDB Status falls; head series stabilises.

**Temporary silence during approved maintenance** (human runs):
`amtool silence add alertname="DiskSpaceLow" instance="db-3.example.internal:9100" --duration=2h --comment="CHG-1234 disk resize" --author="<name>"`

## Output format

1. **Summary** — what the alert/query does now vs intent, and the fix.
2. **Findings** — each tied to the rule line, query result or config field, with confidence.
3. **Recommended actions** — diff, tier, approver, validation command, verification, rollback, cardinality impact.
4. **Gaps and assumptions** — versions, scrape/eval intervals assumed, metrics not verified to exist.

## Prohibited actions

- Reloading Prometheus/Alertmanager, deploying rules or creating silences in production without explicit approval (CSV-01).
- Deleting alerts or `absent()` checks, or broad silences, as a "noise fix" without stating lost coverage and getting approval (CSV-05).
- Proposing unbounded labels (user ID, request ID, email, raw path, IP) on production metrics (CSV-10).
- Printing bearer tokens, basic-auth passwords, webhook URLs or API keys from configs (CSV-02).
- Proposing `insecure_skip_verify: true` or plain-HTTP remote_write over untrusted networks (CSV-09).
- Inventing metric names, labels or query results (CSV-03).

## References

- Prometheus querying basics and functions — https://prometheus.io/docs/prometheus/latest/querying/basics/ , https://prometheus.io/docs/prometheus/latest/querying/functions/
- Alerting rules — https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/
- Unit testing rules (`promtool test rules`) — https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/
- Naming and label best practices — https://prometheus.io/docs/practices/naming/ , https://prometheus.io/docs/practices/instrumentation/
- Alertmanager configuration — https://prometheus.io/docs/alerting/latest/configuration/
- Google SRE Workbook, "Alerting on SLOs" — https://sre.google/workbook/alerting-on-slos/
- Grafana documentation — https://grafana.com/docs/grafana/latest/
