---
title: "Part 8 - Analytics, BI and Governance with Trino, Superset and DataHub"
date: 2026-12-16
description: Build a personal private cloud with palm sized system on chips (SoCs)
draft: true
menu:
  sidebar:
    name: Part 8 - Analytics, BI and Governance
    identifier: private-cloud-part8
    parent: private-cloud
    weight: 21
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---

[Part 7]({{< relref "posts/Build a Private Cloud with System on Chips/Part 7 - Mount a Lakehouse and an AI Store/index.md" >}}) gave the private cloud a lakehouse: RustFS with its built-in Iceberg REST catalog, and a Spark pipeline that refines NOAA's weather history into bronze, silver and gold Iceberg tables. Tables are only useful once people can ask them questions, and only trustworthy once they can see where the answers came from. So this part adds two layers. Analytics and BI: Trino for SQL, Superset for dashboards, and Kueue to share the cluster between queries and the pipeline. And governance with DataHub, because lineage is central to a modern data architecture: when a number on a dashboard looks wrong, the first question is where it came from, the second is what else it feeds, and DataHub answers both, from the raw NOAA files through every Spark job and table to the charts, alongside domains, data products and owners.

It also finishes retracing the 2018 series that Part 7 started with: its [third part](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-2) asked Presto five questions about extreme weather in New York's Central Park and charted the answers in Tableau. Every manifest and script is in [`private-cloud/part-8`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/README.md).

| 2018 | 2026 |
|---|---|
| Presto | Trino, scaled to zero when idle |
| Tableau | Superset |
| (nothing) | Kueue: queries and the pipeline share one cluster |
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

Only the coordinator, with a 1 GiB heap, stays up; the workers come and go with the queries. That is the job of [KEDA](https://keda.sh), Kubernetes Event-driven Autoscaling, a CNCF graduated project. Out of the box, Kubernetes' own Horizontal Pod Autoscaler scales on CPU and memory, and never below one replica; KEDA adds the two things it lacks. Its scalers read demand from outside the pods (a queue's length, a Kafka consumer's lag, a Prometheus query, or any HTTP endpoint that returns a number), and it can scale a Deployment all the way to zero and back. Here a `ScaledObject` points its metrics-api scaler at Trino's own `/metrics` ([`keda/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/keda)):

```
minReplicaCount: 0
maxReplicaCount: 8                  # Superset asks for eight workers per query
cooldownPeriod: 300                 # back to zero five minutes after the last query
triggers:
- type: metrics-api                 # a query waiting for a worker raises RequiredWorkers
  metadata: {url: "http://trino.lakehouse.svc:8080/metrics", format: prometheus,
             valueLocation: trino_execution_name_ClusterSizeMonitor_RequiredWorkers, targetValue: "1"}
- type: metrics-api                 # then one worker per two running queries
  metadata: {url: "http://trino.lakehouse.svc:8080/metrics", format: prometheus,
             valueLocation: trino_execution_name_QueryManager_RunningQueries, targetValue: "2"}
- type: metrics-api                 # and one per queued query
  metadata: {url: "http://trino.lakehouse.svc:8080/metrics", format: prometheus,
             valueLocation: trino_execution_name_QueryManager_QueuedQueries, targetValue: "1"}
```

A query that finds no worker simply waits a few seconds for the first one to start.

### Step 2: Part 3's five questions, answered by Trino

The 2018 Presto view needed `array_agg`, a `MAP` and a `tmax > -1767` filter; now it is a plain filter, saved as an Iceberg view:

```
CREATE OR REPLACE VIEW lake.noaa_gold.central_park_daily AS
SELECT obs_date, year, month, day, tmax_f AS tmax, tmin_f AS tmin, prcp_in, snow_in
FROM lake.noaa_silver.daily_weather
WHERE station_id = 'USW00094728';
```

Eight years and a whole new stack later, the answers match to the hundredth, even after silver drops every value that failed one of NOAA's quality checks:

| Question | 2018 (Presto) | 2026 (Trino on Iceberg) | SQL (Trino) |
|---|---|---|---|
| Hottest day | 105.98 °F, 1936-07-09 | 105.98 °F, 1936-07-09 | `SELECT max(tmax), max_by(obs_date, tmax) FROM lake.noaa_gold.central_park_daily` |
| Coldest day | -14.98 °F, 1934-02-09 | -14.98 °F, 1934-02-09 | `SELECT min(tmin), min_by(obs_date, tmin) FROM lake.noaa_gold.central_park_daily` |
| Warmest month | July 1999, 81.36 °F | July 1999, 81.36 °F | `SELECT year, month, avg((tmax + tmin) / 2) AS t FROM lake.noaa_gold.central_park_daily GROUP BY year, month ORDER BY t DESC LIMIT 1` |
| Coldest month | February 1934, 19.90 °F | February 1934, 19.90 °F | `SELECT year, month, avg((tmax + tmin) / 2) AS t FROM lake.noaa_gold.central_park_daily GROUP BY year, month ORDER BY t LIMIT 1` |
| Wettest month | August 2011, 18.95 in | August 2011, 18.95 in | `SELECT year, month, sum(prcp_in) AS p FROM lake.noaa_gold.central_park_daily GROUP BY year, month ORDER BY p DESC LIMIT 1` |

### Step 3: Superset instead of Tableau

[Superset](https://superset.pradeepr.cloud) gives the SQL editor and the dashboards, on Trino, with its own metadata in a small PostgreSQL. It signs in with the same GitHub identity through Dex. One script builds the datasets, charts and dashboards through Superset's REST API, so they can be rebuilt at any time ([`superset/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/superset)):

* **Weather by location** brings back the 2018 Tableau workbook for any station: pick a state and a station, and see its typical year (monthly temperatures with snowfall, highs and lows, rainfall across the years) above its long-term trend.
* **US climate since 1895** uses the 1991–2020 normals in the gold tables, which is what the 2018 answers lacked. The coldest month on record, February 1934, fell in the warmest decade of the 20th century in this data: averaged over the contiguous US, the 1930s ran 0.26 °F above the normal, while the 2020s so far run 1.12 °F above it, shown year by year, on a map of the states, and by state and decade.
* **On this day** answers "what was the hottest, coldest and wettest this date has ever been here?" for any day of the year, next to today's weather.

On this day needed one more table. Its question cuts across the years: one date, every year since a station's records began. Silver is partitioned by decade, which suits the pipeline (the daily run replaces only the current decade) and questions about a period of time, but for one date it has to read all 48 million rows, about 22 seconds per chart. Iceberg gives a table one partition layout, so the pipeline writes a second gold table, `noaa_gold.daily_by_calendar_day`: the same daily rows with each station's name and state, partitioned by month and day:

```
CREATE TABLE lake.noaa_gold.daily_by_calendar_day (station_id STRING, name STRING, state STRING, obs_date DATE,
  year INT, month INT, day INT, tmax_f DOUBLE, tmin_f DOUBLE, tavg_f DOUBLE, prcp_in DOUBLE, snow_in DOUBLE)
USING iceberg PARTITIONED BY (month, day)
```

A date now reads one partition of about 130,000 rows, and the same query takes 2 seconds. The cost is a copy of silver, a few hundred megabytes, rewritten on every run. Sorting silver's files by month and day inside each decade would let Trino skip most files without a copy, at a somewhat higher query time; a gold table shaped for one way of asking is the simpler answer.

Today's weather comes from the warehouse first. NOAA publishes a day or two late, so for every station that has no value for today yet, a job every four hours asks [Open-Meteo](https://open-meteo.com), a free public weather API, and writes the answer, with its source and time, into `noaa_gold.today_weather`.

### Step 4: Trino and Spark share the private cloud through Kueue

The six Pis and the RTX 4090 machine, an amd64 node with 32 CPUs and 64 GiB that Kueue knows as the flavor `4090` (its CPUs and memory, not its GPU), now carry two very different workloads: a Spark pipeline that wants every core for a few minutes a day, and Trino queries that arrive whenever someone opens a dashboard. Rather than giving each its own fixed slice of the cluster, Kueue puts both in one cohort and lets them lend each other whatever is idle ([`kueue/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/kueue)).

```
cohort lakehouse
  ClusterQueue trino      interactive (1000)   4090: 4 CPU, 20 GiB
  ClusterQueue lakehouse  batch (100)          pi-workers: 7 CPU, 16 GiB, then 4090: 12 CPU, 32 GiB
```

The animation plays the whole story through: Spark fills the Pis and spills onto the 4090 node, a dashboard query makes KEDA ask for Trino workers, and Kueue hands Trino its share back by shrinking Spark rather than stopping it. DataHub collects the lineage and metadata of everything along the way.

<video src='/mysite/public/files/private-cloud/Lakehouse_ComputeSharing.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

**Trino scales to zero.** Only the coordinator stays up. [KEDA](https://keda.sh) reads Trino's own `/metrics` and starts workers when a query is waiting, up to eight (Superset's connection asks Trino to wait for all eight), and removes them five minutes after the last query. Each worker is a plain pod to Kueue, so it is admitted against Trino's quota, placed on the 4090 node by its flavor, and held back, scheduling-gated, whenever the budget is spent. Trino stays on the 4090 node on purpose: it spreads work evenly and waits for its slowest worker, and a single worker on a Pi made the same queries five times slower.

**Spark grows with Dynamic Allocation.** The pipeline starts with one executor and asks for more as tasks back up, and Kueue admits every step as a new workload slice of an [elastic workload](https://github.com/kubernetes-sigs/kueue/tree/main/keps/77-dynamically-sized-jobs). Spark's queue lists the Pis first, so the whole job, driver and executors, runs on the Pis next to the data: the driver and up to six executors, which is what the Pis' free memory holds, and a full backfill takes 29 minutes. A growing job keeps the flavor it started on, because Kueue never splits a pod set across flavors, so the 4090 node is Spark's overflow: a second job that finds the Pis busy runs there instead, and can borrow Trino's idle share while Trino has no queries. The same backfill takes 12 minutes there with 15 executors.

```
metadata:
  annotations:
    kueue.x-k8s.io/elastic-job: "true"
    kueue.x-k8s.io/partial-preemption: "true"
spec:
  dynamicAllocation: {enabled: true, initialExecutors: 1, minExecutors: 1, maxExecutors: 6}
  executor:
    annotations:
      kueue.x-k8s.io/podset-partial-preemption-min-retained-count: "1"
```

**Trino takes back only what it needs.** Without it, when queries arrive while Spark is borrowing, Kueue evicts the whole Spark application, which then restarts from scratch. With [partial preemption (KEP-975)](https://github.com/kubernetes-sigs/kueue/tree/main/keps/975-partial-preemption), Kueue shrinks the executors instead: it evicts the youngest ones, never the driver and never below the floor, and Spark's decommissioning migrates their shuffle and cached blocks to the executors that stay. In a test during a backfill on the 4090 node, Spark gave up two executors one at a time as KEDA asked for workers, the pipeline kept running and finished with identical tables, and Spark's replacement executors waited, gated, until Trino was done. Each hand-over takes about a minute, the time an executor needs to finish its running tasks and move its blocks.

**The daily run.** One CronJob runs it at 12:30 UTC, after NOAA's daily update: an init container lands the day's raw files, then a small launcher creates the pipeline's SparkApplication and waits for it ([`pipeline/25-daily.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/pipeline/25-daily.yaml)). The Spark Operator's own ScheduledSparkApplication looks like the obvious choice, but it copies only the labels onto the applications it creates, not the annotations, so every daily run would lose `elastic-job` and `partial-preemption`. A finished run holds no quota and no node resources, only its driver's log, and it removes itself three days after it ends (`timeToLiveSeconds: 259200`).

Both features are recent: Spark Dynamic Allocation under Kueue and partial preemption arrived in [Kueue v0.21](https://github.com/kubernetes-sigs/kueue/releases/tag/v0.21.0), the latter as an alpha feature behind the `PartialPreemption` gate. I am one of the authors of KEP-975, and several of the Dynamic Allocation fixes running here are mine:

* [#18397](https://github.com/kubernetes-sigs/kueue/pull/18397): charge an elastic job once while its workload slice is being replaced, instead of counting both slices against the quota
* [#18547](https://github.com/kubernetes-sigs/kueue/pull/18547): count ready executor pods for PodsReady
* [#18701](https://github.com/kubernetes-sigs/kueue/pull/18701): admit an elastic SparkApplication again under a new slice
* [#18772](https://github.com/kubernetes-sigs/kueue/pull/18772): wait for the initial executors before declaring PodsReady with Dynamic Allocation
* [#18773](https://github.com/kubernetes-sigs/kueue/pull/18773): honor `sparkConf` for the executor count and Dynamic Allocation settings

<!-- TODO: lineage screenshot from DataHub, dashboard screenshot from Superset, Kueue/KEDA scaling screenshot -->

### Step 5: DataHub for lineage and governance

The 2018 series had no answer to "where did this table come from?". [DataHub](https://datahub.pradeepr.cloud) does: a catalog of every dataset, job and dashboard, with lineage between them, plus the governance on top, such as domains, data products, tags and owners. Its images are built for arm64, so it runs on the Pis ([`datahub/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/datahub)).

**Provisioning.** DataHub's metadata service needs a search index, a change log and a database. Rather than its prerequisites chart, they are three small pieces: a single-node OpenSearch 2.19, a single-node Kafka 4 in KRaft mode (no ZooKeeper; DataHub serves the schema registry itself), and a database in the PostgreSQL that Superset already uses. Then the chart, with sign-in through Dex like the other consoles:

```
$ kubectl apply -f 10-opensearch.yaml -f 20-kafka.yaml
$ create-db.sh datahub
$ helm install datahub datahub/datahub --version 1.1.16 -n datahub -f datahub-values.yaml
```

```
datahub-gms:      {service: {type: ClusterIP}}     # the chart defaults to LoadBalancer, which takes a LAN address
datahub-frontend:
  service: {type: ClusterIP}
  oidcAuthentication:
    enabled: true
    provider: other
    clientId: datahub
    discoveryUri: https://auth.pradeepr.cloud/dex/.well-known/openid-configuration
    user_name_claim: preferred_username             # the GitHub login
```

**Metadata in.** Three ingestion recipes, run as a Kubernetes Job, read the Iceberg tables from RustFS's catalog, the same tables and views as Trino sees them, and Superset's charts and dashboard. The Spark pipeline reports its own lineage while it runs, through DataHub's Spark listener ([docs](https://docs.datahub.com/docs/metadata-integration/java/acryl-spark-lineage)), and beyond the listener itself three settings matter:

```
spark.extraListeners: datahub.spark.DatahubSparkListener
spark.datahub.metadata.dataset.hivePlatformAlias: iceberg   # catalog tables meet the ones from the Iceberg source
spark.datahub.coalesce_jobs: "false"                        # one job per write, not one for the whole run
spark.datahub.metadata.dataset.materialize: "true"          # the raw S3 files become datasets too
```

The coalescing one is easy to miss. By default the listener merges a whole Spark application into one job with every input and every output, and since the pipeline reads back the tables it writes, each table then appeared upstream of itself. With one job per write, DataHub walks from a Trino view back through the layers to the raw files:

```
view       trino      lake.noaa_gold.central_park_daily
  table      trino      lake.noaa_silver.daily_weather
    table      iceberg    noaa_silver.daily_weather
      job        spark      overwrite_by_expression.lake_noaa_silver_daily_weather
        table      iceberg    noaa_bronze.observations
          job        spark      overwrite_by_expression.lake_noaa_bronze_observations
            files      s3         noaa-raw/ghcnd_hcn, noaa-raw/by_year/..., ghcnd-stations.txt
```

**Governance.** The weather data sits in the domain *Reference Data › Climate and Weather*, every table carries its layer as a tag (`raw`, `bronze`, `silver`, `gold`), and the gold tables with the Central Park view form one data product, *NOAA GHCN-Daily (US HCN)*: the thing to hand to someone who wants the data without the pipeline behind it.

Both sites sit behind the same GitHub sign-in at Envoy Gateway as the other consoles ([`gateway/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/gateway)).

<!-- TODO: Superset dashboard, DataHub lineage and Kueue/KEDA scaling screenshots -->
