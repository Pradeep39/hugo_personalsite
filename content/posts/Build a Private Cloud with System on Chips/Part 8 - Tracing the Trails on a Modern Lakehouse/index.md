---
title: "Part 8 - Tracing the Trails of a 2018 Data Lake on a Modern Lakehouse"
date: 2026-12-16
description: Build a personal private cloud with palm sized system on chips (SoCs)
draft: true
menu:
  sidebar:
    name: Part 8 - Modern Lakehouse
    identifier: private-cloud-part8
    parent: private-cloud
    weight: 21
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---

In 2018 I wrote a three part series, *Embrace Choice: Curate and Analyze NOAA Weather Dataset using Big Data Engines Hive/Spark & Presto* ([part 1](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla/), [part 2](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-1), [part 3](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-2)). It curated NOAA's daily weather history with Hive, then again with Spark, stored the result as ORC tables in a Hive metastore, and asked Presto five questions about extreme weather in New York's Central Park. That was the data lake of its day, on a managed Hadoop platform in the cloud.

This part traces the same trails on a modern lakehouse, on the private cloud's Raspberry Pis and its GPU node: the files and tables live in RustFS from [Part 7]({{< relref "posts/Build a Private Cloud with System on Chips/Part 7 - Mounting a Lakehouse and an AI Store on a new Object store/index.md" >}}), the tables are Apache Iceberg, one PySpark job does the curation, Trino answers the questions, Superset draws the charts, and DataHub records where every table came from. Every manifest and script is in [`private-cloud/part-8`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/README.md).

| 2018 data lake | 2026 lakehouse |
|---|---|
| Hive metastore | RustFS's built-in Iceberg REST catalog |
| ORC tables, `CLUSTERED BY ... INTO 6 BUCKETS` | Iceberg tables, hidden partition `bucket(16, station_id)` |
| Hive RegexSerDe, then Scala with 128-field case classes | one PySpark job with `substring()` and `posexplode()` |
| Presto | Trino |
| Tableau | Superset |
| (nothing) | DataHub: lineage, ownership, glossary |

### Step 1: An Iceberg catalog inside the object store

An Iceberg table needs a catalog that records which metadata file is its current version. RustFS has one built in: the table catalog is still in preview, but it is fully functional and speaks the standard [Iceberg REST catalog spec](https://iceberg.apache.org/rest-catalog-spec/) at `/iceberg/v1`, so Spark and Trino use it with their stock Iceberg REST settings (RustFS tests PyIceberg and DuckDB against it as well), and there is no Polaris, Nessie or Hive metastore to run. A bucket becomes a warehouse with one command, and Spark and Trino get their own key, limited to two buckets ([`catalog/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/catalog)):

```
$ rc admin table warehouse enable rustfs/lakehouse
$ rc table namespace create lake/lakehouse/noaa_bronze
```

Every request is signed with SigV4, exactly like an S3 call, so the catalog needs no credentials of its own. Exploring it takes nothing more than `curl`:

```
$ S3="--aws-sigv4 aws:amz:us-east-1:s3 --user $AWS_ACCESS_KEY_ID:$AWS_SECRET_ACCESS_KEY"
$ curl -s $S3 "http://rustfs-svc.rustfs.svc:9000/iceberg/v1/config?warehouse=lakehouse"
{"defaults": {"prefix": "lakehouse", "rustfs.catalog-backing": "object", ...}, "endpoints": [21 endpoints]}
$ curl -s $S3 http://rustfs-svc.rustfs.svc:9000/iceberg/v1/lakehouse/namespaces
{"namespaces": [["noaa_bronze"], ["noaa_silver"], ["noaa_gold"]]}
$ curl -s -o /dev/null -w '%{http_code}\n' http://rustfs-svc.rustfs.svc:9000/iceberg/v1/lakehouse/namespaces
403
```

The 21 endpoints cover namespaces, tables, commits, renames and views. `rc table` reads the same API from the command line, down to snapshots and the current metadata pointer:

```
$ rc table show lake/lakehouse/noaa_bronze/observations
$ rc table snapshot list lake/lakehouse/noaa_bronze/observations
$ rc table metadata show lake/lakehouse/noaa_bronze/observations
```

Two details stand out. Table metadata lives under a reserved prefix, `.rustfs-table/`, that plain S3 calls cannot touch, while data files go to `tables/<table id>/`. And the catalog enforces its own permissions on those data files: writing into a table that already exists needs `admin:SetTableMetadata` on the table, so without it the first write into a new table works and every later one fails with `403 AccessDenied`. The commits are strict too. A `CREATE OR REPLACE` of an existing table, or an overwrite of a table that has no snapshot yet, is refused, so the jobs below create each table once, append the first time, and overwrite or replace partitions after that.

### Step 2: Spark Operator, queued by Kueue

The [Kubeflow Spark Operator](https://github.com/kubeflow/spark-operator) runs each `SparkApplication` in namespace `lakehouse`, and Kueue from [Part 5]({{< relref "posts/Build a Private Cloud with System on Chips/Part 5 - Notebooks with Kueue/index.md" >}}) admits it only when there is quota for it; Step 7 shows how that queue grows into one Trino and Spark share across the whole private cloud ([`spark/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/spark)):

```
$ helm install spark-operator spark-operator/spark-operator --version 2.6.1 -n spark-operator \
    --create-namespace -f spark-operator-values.yaml
$ kubectl apply -f kueue-queues.yaml
```

### Step 3: Land the raw files, then refine them into a warehouse

The 2018 recipe downloaded the archive, parsed it, and overwrote the result. This time the data flows through layers, so every number in a chart can be traced back to the file it came from, and a daily refresh touches only what changed ([`pipeline/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/pipeline)).

**Raw.** [`ingest.sh`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/pipeline/ingest.sh) lands NOAA's files in `s3://noaa-raw` unchanged, under the dataset version NOAA stamps on every update (`3.35-upd-2026121518`), so older loads are never overwritten and any of them can be replayed. A one-time backfill fetches the HCN archive, 1,218 station files and 2.6 GB of fixed-width text. A daily CronJob fetches only NOAA's current-year file, `by_year/2026.csv.gz`: 134 MB covering every station in the world, already in rows.

```
noaa-raw/ghcnd_hcn/version=3.35-upd-2026121518/USW00094728.dly ...
noaa-raw/by_year/version=3.35-upd-2026121518/2026.csv.gz
noaa-raw/reference/version=3.35-upd-2026121518/ghcnd-stations.txt, ghcnd-inventory.txt, ghcnd-states.txt
```

**Bronze, silver, gold.** One PySpark job, [`noaa_pipeline.py`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/pipeline/noaa_pipeline.py), builds three namespaces in the catalog. Reading the archive takes two functions where Hive needed a 128-group regular expression: `substring()` for NOAA's fixed positions, and one `posexplode()` to turn each line's 31 day columns into rows.

| Layer | Table | Rows | Holds |
|---|---|---|---|
| bronze | `noaa_bronze.observations` | 274,369,026 | every observation as NOAA published it, with its source file, NOAA version and load time |
| silver | `noaa_silver.daily_weather` | 48,234,082 | one row per station and day, only values that passed NOAA's quality checks, in °C and °F |
| gold | `noaa_gold.dim_station` | 1,218 | station, state, location, years of record |
| gold | `noaa_gold.station_monthly` | 1,593,239 | monthly means, extremes, hot and frost days, rain and snow, 1991–2020 normals and the anomaly against them |
| gold | `noaa_gold.state_annual` | 6,501 | state by year: temperature anomaly, precipitation against normal, hot days |

The backfill takes about half an hour on the Pis. After that, a daily ScheduledSparkApplication replaces only bronze's current year and silver's current decade, with Iceberg's `overwritePartitions()`, rebuilds the small gold tables, and skips a NOAA version it has already loaded. The gold tables are shaped for the next part: Superset can chart them without touching 274 million rows, and notebooks can read them straight from the catalog with PyIceberg or DuckDB.

### Step 4: Part 3's five questions, answered by Trino

Trino reads the same catalog ([`trino/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/trino)). The 2018 Presto view needed `array_agg`, a `MAP` and a `tmax > -1767` filter; now it is a plain filter, saved as an Iceberg view:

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

### Step 5: Superset instead of Tableau

[Superset](https://superset.pradeepr.cloud) gives the SQL editor and the dashboard "New York Central Park weather since 1869", on Trino, with its own metadata in a small PostgreSQL ([`superset/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/superset)). It signs in with the same GitHub identity through Dex.

### Step 6: DataHub for lineage and governance

The 2018 series had no answer to "where did this table come from?". [DataHub](https://datahub.pradeepr.cloud) does, and it runs on the Pis too, with its own OpenSearch and Kafka ([`datahub/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/datahub)). Ingestion recipes read the Iceberg catalog, Trino and Superset, and the Spark job reports its own lineage through DataHub's Spark listener. With `hivePlatformAlias=iceberg`, so the job's tables meet the catalog's, DataHub walks from a Trino view back through the layers to the job and the bronze table that fed it:

```
view       trino      lake.noaa_gold.central_park_daily
  table      trino      lake.noaa_silver.daily_weather
    table      iceberg    noaa_silver.daily_weather
      job        spark      noaa-pipeline-backfill
        table      iceberg    noaa_bronze.observations
```

Both sites sit behind the same GitHub sign-in at Envoy Gateway as the other consoles ([`gateway/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/gateway)).

### Step 7: Trino and Spark share the private cloud through Kueue

The six Pis and the GPU node, an amd64 machine with 32 CPUs and 64 GiB, now carry two very different workloads: a Spark pipeline that wants every core for a few minutes a day, and Trino queries that arrive whenever someone opens a dashboard. Rather than giving each its own fixed slice of the cluster, Kueue puts both in one cohort and lets them lend each other whatever is idle ([`kueue/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/kueue)).

```
cohort lakehouse
  ClusterQueue trino      interactive (1000)   hpomen45l: 4 CPU, 20 GiB
  ClusterQueue lakehouse  batch (100)          hpomen45l: 12 CPU, 32 GiB, then pi-workers: 5 CPU, 12 GiB
```

**Trino scales to zero.** Only the coordinator stays up. [KEDA](https://keda.sh) reads Trino's own `/metrics` and starts workers when a query is waiting, up to four, and removes them five minutes after the last query. Each worker is a plain pod to Kueue, so it is admitted against Trino's quota, placed on the GPU node by its flavor, and held back, scheduling-gated, whenever the budget is spent. Trino stays on the GPU node on purpose: it spreads work evenly and waits for its slowest worker, and a single worker on a Pi made the same queries five times slower.

**Spark grows with Dynamic Allocation.** The pipeline starts with one executor and asks for more as tasks back up, up to 15, which is the cohort's GPU-node capacity minus the driver. Kueue admits every step as a new workload slice of an [elastic workload](https://github.com/kubernetes-sigs/kueue/tree/main/keps/77-dynamically-sized-jobs), lending Spark Trino's idle share when Trino has no queries. On the GPU node the backfill takes 12 minutes instead of 32 on the Pis.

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
