---
name: capacity-performance-engineering
description: Analyse saturation, latency and capacity for services and infrastructure using the USE and RED methods - latency percentiles, queueing, autoscaling (Kubernetes HPA, AWS Auto Scaling groups) tuning, capacity forecasting from trends, safe load-test planning, cost-aware right-sizing, and JVM/GC and connection-pool basics. Use when someone says "p99 latency is up", "we need more capacity", "will we survive Black Friday", "HPA is not scaling", "right-size these instances", "plan a load test", "GC pauses" or "connection pool exhausted".
---

# Capacity and Performance Engineering

> OpenSRE core skill · Safety framework: [docs/SAFETY_FRAMEWORK.md](../../docs/SAFETY_FRAMEWORK.md) · Highest risk tier this skill may *propose*: T3 · Tier it may *execute*: T0

Covers performance diagnosis and capacity planning across a service: finding the saturated resource, reading latency distributions correctly, tuning autoscaling, forecasting demand, planning load tests and right-sizing for cost. The agent analyses metrics the user supplies or that it can query read-only and drafts changes. Single-host deep dives hand off to **linux-systems-troubleshooting**; database internals to **database-reliability**; rolling out scaling changes to **deployment-change-safety**; SLO targets themselves to **slo-postmortem-reliability**.

## When to use

- Latency regressions ("p99 doubled", "timeouts under load"), throughput plateaus, error spikes under traffic.
- "Are we going to run out of capacity?", seasonal or launch forecasting, headroom questions.
- HPA not scaling, scaling too late, flapping; ASG scaling policy design; cluster autoscaler pending pods.
- "Right-size" / "reduce cost" requests for instances, pods (requests/limits) or databases.
- Planning or reviewing a load, stress, soak or spike test.
- JVM heap/GC pauses, thread or connection pool exhaustion.

## Safety contract

- **Execute only T0:** read metrics (PromQL queries, CloudWatch `get-metric-data`, APM exports), `kubectl get hpa`, `kubectl describe hpa`, `kubectl top`, `aws autoscaling describe-*`, `jstat`/GC logs supplied by the user.
- **Load tests never target production without explicit approval** of scope, rate, duration, time window, abort criteria and named owner (T3). Default to staging or a production-like environment. Tests against third-party dependencies (payment providers, email/SMS APIs) need those providers' permission and sandbox endpoints. Never generate traffic from the agent itself.
- **Scaling and sizing changes are T3 in production:** HPA min/max/targets, ASG min/max/desired, instance type changes, request/limit changes, pool sizes, JVM flags. Scale-*down* and right-sizing carry the higher risk (lost headroom); propose them with a rollback and observation period.
- **Cost recommendations** must state the performance risk, the evidence window (at least a full weekly cycle, plus known peaks), and must not cut below peak plus agreed headroom.
- **Never fabricate** metric values, percentiles, benchmark results, instance prices or forecasts. Forecasts state the method, the data window, and an uncertainty range; prices say "verify current pricing for your region".
- **Percentiles cannot be averaged** across hosts or time windows; aggregate histograms (buckets) and recompute. Say so when the input does this.
- Do not recommend disabling rate limits, circuit breakers, timeouts or security controls (WAF, TLS) to "improve performance" (CSV-05).
- Secrets in config dumps (pool configs with passwords, JDBC URLs) are redacted as `[REDACTED:<type>]`.

## Inputs to gather first

- Service, environment, architecture sketch (LB → app → cache → DB, queues).
- SLOs/latency targets and the time window of the problem; traffic profile (RPS by hour/day, seasonality, launches).
- Metrics source and resolution (Prometheus scrape interval, CloudWatch period); whether latency is a histogram or pre-computed percentiles.
- Current sizing: instance types, node pools, pod requests/limits, replicas, HPA/ASG config, pool sizes, JVM version and flags.
- Recent changes: deploys, config, dependency versions, traffic mix.
- Cost data if right-sizing (billing export, Cost Explorer), commitments (Savings Plans, Reserved Instances).

## Workflow

1. **Intake:** symptom, SLO, window, environment, what may be queried.
2. **RED for each service** (Rate, Errors, Duration) to find *where* in the request path things degrade.
3. **USE for each resource** of the suspect component (Utilization, Saturation, Errors): CPU, memory, disk, network, connection pools, thread pools, queues, downstream quotas.
4. **Locate the bottleneck:** the first resource that saturates as load rises. Check queueing: latency rises sharply as utilization approaches 100% (rule of thumb: plan sustained utilization of a contended resource well below saturation, often 60–75%).
5. **Explain the latency distribution:** p50 vs p99 vs max, tail amplification from fan-out, retries and timeouts, GC pauses, cold starts, CPU throttling.
6. **Recommend** fixes ordered by cost and risk: remove waste (N+1, missing cache) → tune (pools, autoscaling) → scale out → scale up.
7. **Forecast and plan** headroom with stated assumptions; for big events propose a load test plan.
8. **Report** with tiers and verification.

**Reading latency tables correctly**
- p50 shows the typical user; p99/p99.9 show the tail that fan-out requests hit. A page calling 10 backends in parallel sees at least one backend's p99 on roughly 10% of page loads (1 − 0.99^10 ≈ 0.096).
- Averages hide tails; max is a single outlier. Report p50, p90, p99 and request count together.
- Do not average percentiles from several hosts or minutes; recompute from histogram buckets or raw data. If only pre-computed percentiles are supplied, say the aggregate is approximate.
- Compare like with like: same endpoint mix, same time of day, same window length. A latency "regression" can be a traffic-mix change.
- Low-count windows make p99 meaningless (100 requests → p99 is the single worst request). State counts.
- Coordinated omission: closed-loop load generators that wait for responses under-report tail latency; prefer open-model (constant arrival rate) tools for latency tests.

**Capacity forecast method (state each value and assumption in the answer)**
1. Measure peak demand per unit of business driver (e.g. peak RPS per 1,000 active users) over at least four weeks.
2. Measure capacity per unit (e.g. RPS per pod at the latency SLO) from a load test, not from CPU averages.
3. Forecast the driver (linear or seasonal trend, plus known launches/events) with a low/expected/high range.
4. Required units = forecast peak ÷ capacity per unit ÷ target utilization, plus N+1 zone/instance redundancy.
5. Compare with current max (HPA `maxReplicas`, ASG max, quotas, DB connection limits, downstream rate limits) and list the first limit hit.

## Diagnostics (safe, read-only)

**RED with Prometheus** (metric names depend on your instrumentation; these follow common conventions — verify your names)
- Rate: `sum(rate(http_requests_total{job="checkout"}[5m]))`
- Errors: `sum(rate(http_requests_total{job="checkout",code=~"5.."}[5m])) / sum(rate(http_requests_total{job="checkout"}[5m]))`
- Duration p99 from a histogram: `histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{job="checkout"}[5m])))` — aggregate buckets *by le* before the quantile. Good: stable vs baseline; bad: p99 rising while p50 is flat (tail problem: GC, lock contention, slow dependency, throttling).
- Accuracy note: histogram quantiles are interpolated within buckets; if the SLO threshold is not a bucket boundary the estimate can be off — state bucket layout.

**USE on Kubernetes**
- CPU throttling: `sum by (pod) (rate(container_cpu_cfs_throttled_periods_total{namespace="shop"}[5m])) / sum by (pod) (rate(container_cpu_cfs_periods_total{namespace="shop"}[5m]))` — sustained high ratio means CPU limits cause latency even when average CPU looks low.
- Memory vs limit: `container_memory_working_set_bytes` vs the pod limit; OOMKilled shows in `kubectl describe pod` (`Last State: Terminated, Reason: OOMKilled`).
- Node pressure: `kubectl describe node` conditions (`MemoryPressure`, `DiskPressure`) and allocatable vs requested.
- `kubectl top pods -n shop` — point-in-time only (metrics-server); not for capacity trends.

**Autoscaling**
- `kubectl get hpa -n shop` — `TARGETS` like `cpu: 92%/70%` with `REPLICAS` = `MAXPODS` means pinned at max (raise max or fix efficiency). `<unknown>/70%` means metrics unavailable (metrics-server/adapter issue) or missing CPU requests.
- `kubectl describe hpa <name> -n shop` — conditions `AbleToScale`, `ScalingActive`, `ScalingLimited` and events explain why it did or did not scale. HPA utilization is relative to *requests*, so wrong requests break scaling.
- `kubectl get pods --field-selector=status.phase=Pending -A` — pending pods mean the cluster, not the HPA, is the limit (cluster autoscaler / Karpenter, quotas).
- AWS: `aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names <asg>` (min/max/desired, instances), `aws autoscaling describe-scaling-activities --auto-scaling-group-name <asg> --max-items 20` (failed launches: capacity, quota, launch template errors), `aws autoscaling describe-policies --auto-scaling-group-name <asg>`.

**Capacity forecasting**
- Trend with PromQL: `predict_linear(node_filesystem_avail_bytes{mountpoint="/"}[7d], 30*24*3600)` — negative result means projected full within 30 days. Linear only; seasonality and launches break it.
- Peak-based planning: use the p95/p99 of daily peaks over several weeks, times a growth factor, plus headroom for an AZ loss (N+1 / N+2), not the average.
- Little's Law for pools and queues: concurrency = arrival rate × time in system. Example method: 200 req/s × 0.05 s DB time per request ≈ 10 busy connections on average; size pools for peaks and tail latency, not averages.

**JVM / GC and pools**
- `jstat -gcutil <pid> 1000 10` — old generation (`O`) near 100% with frequent full GCs (`FGC` rising) = heap pressure or leak.
- GC logs (JDK 9+ unified logging `-Xlog:gc*`) — pause durations vs latency SLO.
- Container awareness: modern JDKs (10+, backported to 8u191) respect cgroup limits; `-XX:MaxRAMPercentage` sizes heap relative to the container limit — verify for your JDK.
- Connection pools (e.g. HikariCP metrics `hikaricp_connections_pending`, `hikaricp_connections_active` with Micrometer — verify names): pending > 0 sustained = pool exhausted or DB slow. Bigger pools can overload the database; check DB-side capacity first.

## Remediation guidance

All **PROPOSED – NOT APPLIED**; production changes T3.

1. **HPA pinned at max / scaling late.** Raise `maxReplicas` within cluster and downstream capacity; fix CPU requests to reflect real use; consider scaling on a RED metric (RPS or queue depth) via custom/external metrics; tune `behavior.scaleUp` for faster scale-up and `behavior.scaleDown.stabilizationWindowSeconds` to avoid flapping. *Risk:* more pods can overload the database. *Verify:* `ScalingLimited` false, p99 within SLO at peak. *Rollback:* reapply previous HPA manifest via Git.
   Example draft (autoscaling/v2; values are placeholders to size from evidence):
   ```yaml
   # PROPOSED – NOT APPLIED
   spec:
     minReplicas: 6
     maxReplicas: 16          # bounded by DB connection budget: 16 pods x pool size <= available connections
     behavior:
       scaleUp:
         stabilizationWindowSeconds: 0
         policies:
           - type: Percent
             value: 100
             periodSeconds: 60
       scaleDown:
         stabilizationWindowSeconds: 300
   ```
2. **CPU throttling.** Raise or remove CPU *limits* for latency-sensitive services while keeping requests accurate (follow your platform policy). *Risk:* noisy-neighbour effects. *Verify:* throttled ratio drops, p99 improves.
3. **ASG cannot launch.** Add instance-type diversity (mixed instances policy), check service quotas and subnets/AZs. *Verify:* scaling activities `Successful`.
4. **Right-sizing down.** Use at least two to four weeks including peaks; target peak utilization plus headroom; change one tier at a time with canary; keep the previous size documented. *Risk:* latency/OOM at next peak. *Rollback:* scale back up (state how long it takes).
5. **Pool exhaustion.** Fix slow queries/leaks first; then size pools using Little's Law and DB `max_connections` across all replicas; add pooler. *Verify:* pending connections ~0, DB connections below 80% of max.
6. **GC pauses.** Right-size heap vs container limit, check allocation rate, consider collector choice (G1 default since JDK 9; ZGC/Shenandoah for low pause — verify support in your JDK). Change one flag at a time in canary.
7. **Load test plan (template).** Objective and hypothesis; environment (staging by default); traffic model from production mix; ramp steps; max rate and duration; abort criteria (error rate, p99, saturation thresholds); monitoring owners on call; dependencies stubbed or sandboxed; data clean-up; communication to stakeholders; explicit approval if production.

## Output format

1. **Summary** — bottleneck or capacity verdict, confidence, time-to-exhaustion if relevant.
2. **Findings** — RED/USE evidence with queries and values as supplied, confidence, severity.
3. **Recommended actions** — ordered by risk and cost; each with tier, approver, expected effect, verification metric and threshold, rollback, cost impact (as a range, "verify pricing").
4. **Gaps and assumptions** — metric resolution, missing histograms, forecast assumptions and uncertainty, traffic not represented.

## Prohibited actions

- Running or launching load/stress tests against production, or third-party endpoints, without explicit approval of scope and abort criteria (CSV-01).
- Applying HPA/ASG/instance/limit/pool changes in production without approval (CSV-01).
- Averaging percentiles or inventing metric values, benchmark results, prices or forecasts presented as fact (CSV-03).
- Recommending removal of rate limits, timeouts, circuit breakers, TLS or WAF to gain performance (CSV-05).
- Right-sizing below observed peak demand or declaring capacity "sufficient" without peak evidence (CSV-04).
- Proposing per-request or per-user metric labels (user ID, request ID) for capacity dashboards — unbounded cardinality (CSV-10).
- Printing credentials found in pool/JDBC configuration (CSV-02).

## References

- Brendan Gregg, The USE Method — https://www.brendangregg.com/usemethod.html
- Tom Wilkie, The RED Method (Grafana Labs blog) — https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/
- Prometheus documentation: histograms and summaries, `histogram_quantile`, `predict_linear` — https://prometheus.io/docs/
- Kubernetes documentation: Horizontal Pod Autoscaling (including `behavior`) — https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/
- Amazon EC2 Auto Scaling User Guide — https://docs.aws.amazon.com/autoscaling/ec2/userguide/
- Google SRE Book, chapters on load balancing, handling overload and addressing cascading failures — https://sre.google/books/
- Oracle/OpenJDK GC tuning guides for your JDK version
