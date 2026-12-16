---
title: "Part 8 - Analytics and BI on the Lakehouse with Trino and Superset"
date: 2026-12-16
description: Build a personal private cloud with palm sized system on chips (SoCs)
draft: true
menu:
  sidebar:
    name: Part 8 - Analytics and BI
    identifier: private-cloud-part8
    parent: private-cloud
    weight: 21
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---

In 2018 I wrote a three part series, *Embrace Choice: Curate and Analyze NOAA Weather Dataset using Big Data Engines Hive/Spark & Presto* ([part 1](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla/), [part 2](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-1), [part 3](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-2)). It curated NOAA's daily weather history into a Hive data lake, then asked Presto five questions about extreme weather in New York's Central Park and charted the answers in Tableau.

[Part 7]({{< relref "posts/Build a Private Cloud with System on Chips/Part 7 - Mounting a Lakehouse and an AI Store on a new Object store/index.md" >}}) rebuilt the curation on the private cloud: RustFS with its built-in Iceberg REST catalog, and a Spark pipeline that refines the raw files into bronze, silver and gold Iceberg tables. This part traces the rest of the 2018 trails on that modern lakehouse: Trino for SQL, Superset for dashboards, Kueue to share the cluster between queries and the pipeline, and DataHub to show where every number came from. Every manifest and script is in [`private-cloud/part-8`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/README.md).

| 2018 data lake | 2026 lakehouse |
|---|---|
| Hive metastore, ORC tables | RustFS's Iceberg REST catalog, Iceberg tables (Part 7) |
| Presto | Trino, scaled to zero when idle |
| Tableau | Superset |
| (nothing) | DataHub: lineage, ownership, glossary |

### Step 1: Trino on the same catalog, scaled to zero

Trino 484 reads the catalog Part 7's pipeline writes, with one catalog file ([`trino/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/trino)):

```
connector.name=iceberg
iceberg.catalog.type=rest
iceberg.rest-catalog.uri=http://rustfs-svc.rustfs.svc:9000/iceberg
iceberg.rest-catalog.warehouse=lakehouse
iceberg.rest-catalog.security=SIGV4
iceberg.rest-catalog.signing-name=s3
iceberg.rest-catalog.view-endpoints-enabled=true
```

Only the coordinator, with a 1 GiB heap, stays up. [KEDA](https://keda.sh) reads Trino's own `/metrics` and starts workers when a query is waiting for one, up to four, and removes them five minutes after the last query ([`keda/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/keda)). A query that finds no worker simply waits a few seconds for the first one to start.

### Step 2: Part 3's five questions, answered by Trino

The 2018 Presto view needed `array_agg`, a `MAP` and a `tmax > -1767` filter; now it is a plain filter, saved as an Iceberg view:

```
CREATE OR REPLACE VIEW lake.noaa_gold.central_park_daily AS
SELECT obs_date, year, month, day, tmax_f AS tmax, tmin_f AS tmin, prcp_in, snow_in
FROM lake.noaa_silver.daily_weather
WHERE station_id = 'USW00094728';
```

Eight years and a whole new stack later, the answers match to the hundredth, even after silver drops every value that failed one of NOAA's quality checks:

| Question | 2018 (Presto) | 2026 (Trino on Iceberg) |
|---|---|---|
| Hottest day | 105.98 °F, 1936-07-09 | 105.98 °F, 1936-07-09 |
| Coldest day | -14.98 °F, 1934-02-09 | -14.98 °F, 1934-02-09 |
| Warmest month | July 1999, 81.36 °F | July 1999, 81.36 °F |
| Coldest month | February 1934, 19.90 °F | February 1934, 19.90 °F |
| Wettest month | August 2011, 18.95 in | August 2011, 18.95 in |

### Step 3: Superset instead of Tableau

[Superset](https://superset.pradeepr.cloud) gives the SQL editor and the dashboard "New York Central Park weather since 1869", on Trino, with its own metadata in a small PostgreSQL ([`superset/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/superset)). It signs in with the same GitHub identity through Dex.

The gold tables also carry 1991–2020 normals, which is what the 2018 answers lacked. The coldest month on record, February 1934, fell in the warmest decade of the 20th century in this data: averaged over the contiguous US, the 1930s ran 0.26 °F above the 1991–2020 normal, while the 2020s so far run 1.12 °F above it. One extreme year says little; a century of anomalies says a lot, and that is the dashboard for the next part.

### Step 4: Trino and Spark share the private cloud through Kueue

The six Pis and the GPU node, an amd64 machine with 32 CPUs and 64 GiB, now carry two very different workloads: a Spark pipeline that wants every core for a few minutes a day, and Trino queries that arrive whenever someone opens a dashboard. Rather than giving each its own fixed slice of the cluster, Kueue puts both in one cohort and lets them lend each other whatever is idle ([`kueue/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/kueue)).

```
cohort lakehouse
  ClusterQueue trino      interactive (1000)   hpomen45l: 4 CPU, 20 GiB
  ClusterQueue lakehouse  batch (100)          hpomen45l: 12 CPU, 32 GiB, then pi-workers: 5 CPU, 12 GiB
```

**Trino scales to zero.** Only the coordinator stays up. [KEDA](https://keda.sh) reads Trino's own `/metrics` and starts workers when a query is waiting, up to four, and removes them five minutes after the last query. Each worker is a plain pod to Kueue, so it is admitted against Trino's quota, placed on the GPU node by its flavor, and held back, scheduling-gated, whenever the budget is spent. Trino stays on the GPU node on purpose: it spreads work evenly and waits for its slowest worker, and a single worker on a Pi made the same queries five times slower.

**Spark grows with Dynamic Allocation.** The pipeline starts with one executor and asks for more as tasks back up, up to 15, which is the cohort's GPU-node capacity minus the driver. Kueue admits every step as a new workload slice of an [elastic workload](https://github.com/kubernetes-sigs/kueue/tree/main/keps/77-dynamically-sized-jobs), lending Spark Trino's idle share when Trino has no queries.

```
metadata:
  annotations:
    kueue.x-k8s.io/elastic-job: "true"
    kueue.x-k8s.io/partial-preemption: "true"
spec:
  dynamicAllocation: {enabled: true, initialExecutors: 1, minExecutors: 1, maxExecutors: 15}
  executor:
    annotations:
      kueue.x-k8s.io/podset-partial-preemption-min-retained-count: "1"
```

**Trino takes back only what it needs.** Without it, when queries arrive while Spark is borrowing, Kueue evicts the whole Spark application, which then restarts from scratch. With [partial preemption (KEP-975)](https://github.com/kubernetes-sigs/kueue/tree/main/keps/975-partial-preemption), Kueue shrinks the executors instead: it evicts the youngest ones, never the driver and never below the floor, and Spark's decommissioning migrates their shuffle and cached blocks to the executors that stay. In a test during the backfill, Spark gave up two executors one at a time as KEDA asked for workers, the pipeline kept running and finished with identical tables, and Spark's replacement executors waited, gated, until Trino was done. Each hand-over takes about a minute, the time an executor needs to finish its running tasks and move its blocks.

Both features are recent: Spark Dynamic Allocation under Kueue and partial preemption arrived in [Kueue v0.21](https://github.com/kubernetes-sigs/kueue/releases/tag/v0.21.0), the latter as an alpha feature behind the `PartialPreemption` gate. I am one of the authors of KEP-975, and several of the Dynamic Allocation fixes running here are mine:

* [#18397](https://github.com/kubernetes-sigs/kueue/pull/18397): charge an elastic job once while its workload slice is being replaced, instead of counting both slices against the quota
* [#18547](https://github.com/kubernetes-sigs/kueue/pull/18547): count ready executor pods for PodsReady
* [#18701](https://github.com/kubernetes-sigs/kueue/pull/18701): admit an elastic SparkApplication again under a new slice
* [#18772](https://github.com/kubernetes-sigs/kueue/pull/18772): wait for the initial executors before declaring PodsReady with Dynamic Allocation
* [#18773](https://github.com/kubernetes-sigs/kueue/pull/18773): honor `sparkConf` for the executor count and Dynamic Allocation settings

<!-- TODO: lineage screenshot from DataHub, dashboard screenshot from Superset, Kueue/KEDA scaling screenshot -->

### Step 5: DataHub for lineage and governance

The 2018 series had no answer to "where did this table come from?". [DataHub](https://datahub.pradeepr.cloud) does, and it runs on the Pis too, with its own OpenSearch and Kafka ([`datahub/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/datahub)). Ingestion recipes read the Iceberg catalog, Trino and Superset, and the Spark job reports its own lineage through DataHub's Spark listener. With `hivePlatformAlias=iceberg`, so the job's tables meet the catalog's, DataHub walks from a Trino view back through the layers to the job and the bronze table that fed it:

```
view       trino      lake.noaa_gold.central_park_daily
  table      trino      lake.noaa_silver.daily_weather
    table      iceberg    noaa_silver.daily_weather
      job        spark      noaa-pipeline-backfill
        table      iceberg    noaa_bronze.observations
```

Both sites sit behind the same GitHub sign-in at Envoy Gateway as the other consoles ([`gateway/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/gateway)).

<!-- TODO: Superset dashboard, DataHub lineage and Kueue/KEDA scaling screenshots -->
