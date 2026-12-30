# Trino: SQL on the lakehouse, scaled to zero

Trino 484 (chart 1.45.0) in namespace `lakehouse`, on the same Iceberg catalog the Spark pipeline writes (RustFS's
built-in REST catalog), scaled by [KEDA](https://keda.sh) and admitted by Kueue.

```sh
./install.sh            # everything, once (Kueue queues, KEDA, Trino, the gold view, Part 3's five questions)
./install.sh views      # (re)create the gold view noaa_gold.central_park_daily
./install.sh check      # Part 3's five questions about Central Park
```

Every step is `helm upgrade --install` or `kubectl apply`, so the script is safe to re-run.

## What the script does

| Step | What | Files |
|---|---|---|
| 1 | Kueue: cohort `lakehouse`, ClusterQueue `trino` (priority `interactive`, 4 CPU and 20 GiB on the 4090 node) and `lakehouse` (the Spark pipeline, `batch`), LocalQueue `trino` | `../kueue/kueue-cohort.yaml` |
| 2 | KEDA 2.21.2 in namespace `keda` | `../keda/keda-values.yaml` |
| 3 | KEDA's user name for Trino's `/metrics` | `keda-trigger-auth.yaml` |
| 4 | Trino: one catalog, the coordinator, 0 to 10 workers by KEDA | `trino-values.yaml` |
| 5 | The gold view, then Part 3's five questions as a check | `10-view-central-park.sql`, `20-extremes.sql` |

## The catalog

One catalog file, `lake`, in `trino-values.yaml`; the key comes from the Secret `lakehouse-s3`:

```
connector.name=iceberg
iceberg.catalog.type=rest
iceberg.rest-catalog.uri=http://rustfs-svc.rustfs.svc:9000/iceberg
iceberg.rest-catalog.warehouse=lakehouse
iceberg.rest-catalog.security=SIGV4
iceberg.rest-catalog.signing-name=s3
iceberg.rest-catalog.view-endpoints-enabled=true
```

RustFS's catalog refuses a drop that also deletes the data (`purgeRequested=true`, which Trino always sends): drop
tables through Spark instead (`DROP TABLE` without `PURGE`), then delete the table's folder in the bucket.

## Scaling: KEDA

Only the coordinator (2 GiB heap in a 4 GiB pod) is always up. KEDA's `ScaledObject` (`server.keda` in the values)
takes the highest worker count any of its triggers asks for:

| Trigger | Workers |
|---|---|
| (always) `minReplicaCount: 1` | 1, so a query never waits for a worker to start (2026-12-30; Superset asks for 1 worker per query) |
| `cron`, 7 am to 11 pm Central | 4, for the public dashboards (2026-12-30, was 10: 4 and 8 warm workers loaded the Today page in the same time, 14.3 vs 13.3 s) |
| `metrics-api`: `ClusterSizeMonitor_RequiredWorkers` (target 1) | more workers while a query waits for a worker |
| `metrics-api`: `QueryManager_RunningQueries` (target 2) | more workers while more than 2 queries run |
| `metrics-api`: `QueryManager_QueuedQueries` (target 1) | more workers while a query is queued |

The three `metrics-api` triggers use `metricType: Value`, so the Horizontal Pod Autoscaler sizes the workers in
proportion to the workers already running, not to the load: every 15 s it asks for
`ceil(current workers x metric / target)` (ignoring ratios within 10% of 1). More workers don't lower the number of
running or queued queries, so sustained load above the target keeps multiplying the count: with 3 queries running
the whole time, 1 -> 2 -> 3 -> 5 -> 8 (`maxReplicaCount`, what Kueue's `trino` queue fits) in about a minute. Exactly 2 running queries keeps the
count where it is. Short dashboard queries (1-5 s, sampled every 10 s) rarely sustain it; a burst of visitors or a
long SQL Lab query at night does. (`metricType: AverageValue` would instead give `ceil(metric / target)` workers:
2 for 3 running queries.) KEDA takes the highest count any trigger asks for: by day at least the cron trigger's 4.

`cooldownPeriod: 300`: five minutes after the last active trigger the workers go back to one (between 8 and 1, the
Horizontal Pod Autoscaler steps down by its own 5-minute window). Trino's `/metrics` wants a user name even without
authentication; the metrics-api scaler sends it as `X-Trino-User` through its `apiKey` header mode.

## Kueue

Each worker carries `kueue.x-k8s.io/queue-name: trino` and `priority-class: interactive`, so it is a plain pod to
Kueue: admitted against Trino's quota, placed on the 4090 node by its flavor, held back (scheduling-gated) when the
quota is spent, and able to reclaim CPU the Spark pipeline borrowed (partial preemption of the pipeline's youngest
executors). Workers shut down gracefully (60 s for running tasks). Trino stays on the 4090 node on purpose: it waits
for its slowest worker, and a single worker on a Pi made the same queries five times slower.

## Notes

- The coordinator was OOMKilled at a 1 GB heap in 1.5 GiB and at 1.5 GB in 2.5 GiB (30 concurrent dashboard queries):
  the JVM needs about 1 to 1.5 GiB beyond the heap, so the heap is half the limit.
- KEDA follows whichever trigger asks for the most: at night a query that finds no worker waits a few seconds for the
  first one to start.
