---
title: "Part 8 - Enable Lakehouse Analytics and Governance with Trino, Superset, Notebooks and DataHub"
date: 2026-12-16
description: "Trino scaled by KEDA, Superset dashboards, Spark Connect notebooks and DataHub lineage on an Iceberg lakehouse, sharing Raspberry Pis through Kueue."
draft: false
menu:
  sidebar:
    name: Part 8 - Analytics, BI and Governance
    identifier: private-cloud-part8
    parent: private-cloud
    weight: 21
tags: ["Kubernetes", "Raspberry Pi", "Private Cloud", "Homelab", "Trino", "KEDA", "Kueue", "Superset", "DataHub", "Apache Iceberg", "Spark Connect"]
categories: ["Private Cloud"]
images: ["hero.png"]
---

[Part 7]({{< relref "posts/Build a Private Cloud with System on Chips/Part 7 - Mount a Lakehouse and an AI Store/index.md" >}}) gave the private cloud a lakehouse: RustFS with its built-in Iceberg REST catalog, and a Spark pipeline that refines NOAA's weather history into bronze, silver and gold Iceberg tables. This part makes those tables useful and trustworthy. For analytics and BI: Trino for SQL, Superset for dashboards, notebooks with Spark, and Kueue to share the cluster between them and the pipeline. For governance, DataHub, because when a number on a dashboard looks wrong, the first question is where it came from and the second is what else it feeds; DataHub answers both, from the raw NOAA files through every Spark job and table to the charts, alongside domains, data products and owners.

### What we are building

The animation plays the whole story through. The pipeline fills the six Raspberry Pis and spills onto the GPU node. A dashboard query makes KEDA ask for Trino workers, and Kueue hands Trino its share back by shrinking Spark rather than stopping it. A notebook's Spark server, which shares the pipeline's queue but runs at Trino's priority, gets in the same way even with all eight Trino workers running: it waits, suspended, only while Kueue takes two more executors from the same pipeline, down to its floor. As the dashboard quiets down, KEDA scales Trino down in two steps. The pipeline asks for its four lost executors back as one request, so the first step, which frees only part of what it needs, changes nothing; once Trino is at zero, all four come back together. DataHub collects the lineage and metadata of everything along the way.

<video src='/mysite/public/files/private-cloud/Lakehouse_ComputeSharing_simple.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

It also finishes retracing the 2018 series that Part 7 started with: its [third part](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-2) asked Presto five questions about extreme weather in New York's Central Park and charted the answers in Tableau. Every manifest and script is in [`private-cloud/part-8`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/README.md).

| 2018 | 2026 |
|---|---|
| Presto | Trino, scaled to zero when idle |
| Tableau | Superset |
| (nothing) | Kueue: queries and the pipeline share one cluster |
| (nothing) | Notebooks: Spark for every user, through Spark Connect |
| (nothing) | DataHub: lineage, ownership, glossary |

### Step 1: Trino on the same catalog, scaled to zero

Trino 484 reads the catalog Part 7's pipeline writes, through one catalog file on RustFS's Iceberg REST catalog. One script installs it with KEDA and Kueue's queues for it, creates the gold view and checks Part 3's answers; [`trino/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/trino) has the script and a README with each step, the catalog file and the scaling triggers:

```
$ trino/install.sh
```

At night only the coordinator, with a 2 GiB heap, stays up; the workers come and go with the queries. That is the job of [KEDA](https://keda.sh) (Kubernetes Event-driven Autoscaling, a CNCF graduated project). Kubernetes' own Horizontal Pod Autoscaler scales on CPU and memory and never below one replica; KEDA's scalers read demand from outside the pods (a queue's length, a Kafka consumer's lag, a Prometheus query, any HTTP endpoint that returns a number), and it scales to zero and back. Here a `ScaledObject` points its metrics-api scaler at Trino's own `/metrics`: a query waiting for a worker, then one worker per two running queries and one per queued query, up to eight.

KEDA follows whichever trigger asks for the most workers. A query that finds none waits a few seconds for the first to start; in the daytime a schedule keeps all eight up, so visitors to the public dashboards in Step 3 never wait.

Trino has no Kueue integration, so its workers use Kueue's plain Pod integration: each worker pod carries the `trino` queue label and the `interactive` priority, and Kueue admits it as a Workload of its own; the coordinator stays outside the quota. KEDA sets how many workers there are, Kueue admits them one by one, so 4 of 8 can start in Trino's idle CPU while the rest wait for the CPU Spark borrowed.

To check the video at the top of this post against the real thing, I replayed its scenario on the cluster, with stand-in Spark pipelines and a notebook, and Trino scaled through KEDA step by step. The recording shows both sides: on the left, KEDA's view of Trino's workers in Headlamp; on the right, Kueue's trino and lakehouse ClusterQueues in KueueViz.

![Time-lapse of the scenario in the video above, recorded on the cluster: KEDA's view of Trino's workers in Headlamp next to Kueue's trino and lakehouse ClusterQueues in KueueViz, as Trino scales 0 to 8 to 4 to 0 and the youngest Spark app gives up its executors and gets them back](/mysite/public/files/private-cloud/Kueue-KEDA-SideBySide-Part8.gif)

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
| Hottest day in New York | 105.98 °F, 1936-07-09 | 105.98 °F, 1936-07-09 | `SELECT max(tmax), max_by(obs_date, tmax) FROM lake.noaa_gold.central_park_daily` |
| Coldest day in New York | -14.98 °F, 1934-02-09 | -14.98 °F, 1934-02-09 | `SELECT min(tmin), min_by(obs_date, tmin) FROM lake.noaa_gold.central_park_daily` |
| Warmest month in New York | July 1999, 81.36 °F | July 1999, 81.36 °F | `SELECT year, month, avg((tmax + tmin) / 2) AS t FROM lake.noaa_gold.central_park_daily GROUP BY year, month ORDER BY t DESC LIMIT 1` |
| Coldest month in New York | February 1934, 19.90 °F | February 1934, 19.90 °F | `SELECT year, month, avg((tmax + tmin) / 2) AS t FROM lake.noaa_gold.central_park_daily GROUP BY year, month ORDER BY t LIMIT 1` |
| Wettest month in New York | August 2011, 18.95 in | August 2011, 18.95 in | `SELECT year, month, sum(prcp_in) AS p FROM lake.noaa_gold.central_park_daily GROUP BY year, month ORDER BY p DESC LIMIT 1` |
| Coldest month across the contiguous US, against normal (new) | not asked: Central Park only | February 1936, 10.15 °F below the 1991-2020 normal | `SELECT m.year, m.month, avg(m.tavg_anomaly_f) AS a FROM lake.noaa_gold.station_monthly m JOIN lake.noaa_gold.dim_station s USING (station_id) WHERE s.state NOT IN ('AK', 'HI') AND m.temp_days >= 25 GROUP BY m.year, m.month HAVING count(*) >= 300 ORDER BY a LIMIT 1` |
| Hottest month across the contiguous US (new) | not asked: Central Park only | July 1901, 78.22 °F; July 1936 close behind, 77.93 °F | `SELECT m.year, m.month, avg(m.tavg_f) AS t FROM lake.noaa_gold.station_monthly m JOIN lake.noaa_gold.dim_station s USING (station_id) WHERE s.state NOT IN ('AK', 'HI') AND m.temp_days >= 25 GROUP BY m.year, m.month HAVING count(*) >= 300 ORDER BY t DESC LIMIT 2` |

The two new rows average the raw HCN station data equally; NOAA's official national rankings use adjusted, area-weighted data, so they can differ.

### Step 3: Superset instead of Tableau

[Superset](https://superset.pradeepr.cloud) gives the SQL editor and the dashboards, on Trino. It signs in with the same GitHub identity through Dex. One script installs it with a small PostgreSQL for its metadata, then builds the datasets, charts and dashboards through Superset's REST API, so they can be rebuilt at any time; [`superset/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/superset) has the script and a README with each step:

```
$ superset/install.sh
```

![Demo: Superset after the GitHub sign-in, from the Central Park dashboard to Today in weather history, US climate since 1895 and a query in SQL Lab](/mysite/public/files/private-cloud/Superset-Part8-395frames.gif)

The three dashboards, all public and read-only at [dashboards.pradeepr.cloud](https://dashboards.pradeepr.cloud):

* **[Weather by location](https://dashboards.pradeepr.cloud/weather-by-location)** brings back the 2018 Tableau workbook for any station: pick a state and a station, and see its typical year (monthly temperatures with snowfall, highs and lows, rainfall across the years) above its long-term trend.
* **[US climate since 1895](https://dashboards.pradeepr.cloud/us-climate)** uses the 1991–2020 normals in the gold tables, which is what the 2018 answers lacked. The coldest month on record, February 1934, fell in the warmest decade of the 20th century in this data, the 1930s, 0.26 °F above the normal. Averaged over the contiguous US, the 2020s so far run 2.21 °F warmer than 1901–1930: 1.30 °F above the 1991–2020 normal, where 1901–1930 ran 0.91 °F below it. The dashboard shows it year by year, on a map of the states, and by state and decade.
* **[Today in weather history](https://dashboards.pradeepr.cloud/today)** puts today's live weather next to every past year of today's date. A map of all 1,218 stations shows how today's high compares with the 1991-2020 normal; click one and the rest of the page is about that station: the share of past years today's high beats, the last year the date was as warm, its records, and the date year by year and decade by decade. A record watch lists the stations closest to a record today.

Today in weather history needed one more table. Its question cuts across the years, one date in every year, and silver is partitioned by decade: that suits the pipeline (the daily run replaces only the current decade), but one date then reads all 48 million rows, about 22 seconds per chart. Iceberg gives a table one partition layout, so the pipeline writes a second gold table, `noaa_gold.daily_by_calendar_day`: the same daily rows with each station's name and state, partitioned by month and day. A date now reads one partition of about 130,000 rows, in 2 seconds, for a few hundred megabytes rewritten on every run. Sorting silver's files by month and day inside each decade would avoid the copy at a somewhat higher query time; a gold table shaped for one way of asking is simpler.

Today's weather comes from the warehouse first. NOAA publishes a day or two late, so for stations with no value for today yet, a job every four hours asks [Open-Meteo](https://open-meteo.com), a free public weather API, and writes the answer, with its source and time, into `noaa_gold.today_weather`.

### Step 4: Trino and Spark share the private cloud through Kueue

The six Pis and the RTX 4090 machine (an amd64 node with 32 CPUs and 64 GiB, the flavor `4090` to Kueue, for its CPUs and memory, not its GPU) carry two very different workloads: a Spark pipeline that wants every core for a few minutes a day, and Trino queries that arrive whenever someone opens a dashboard. Instead of fixed slices, Kueue puts both in one cohort and lets them lend each other whatever is idle ([`kueue/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/kueue)).

```
cohort lakehouse
  ClusterQueue trino      interactive (1000)   4090: 4 CPU, 20 GiB
  ClusterQueue lakehouse  batch (100)          pi-workers: 7 CPU, 16 GiB, then 4090: 12 CPU, 32 GiB
```

The animation at the top of this post plays this sharing through, from the pipeline filling the Pis to Trino scaling back to zero.

**Trino on Kueue.** Each worker KEDA starts is a plain pod to Kueue: admitted against Trino's quota, placed on the 4090 node by its flavor, and held back, scheduling-gated, whenever the budget is spent. Trino stays on the 4090 node on purpose: it waits for its slowest worker, and a single worker on a Pi made the same queries five times slower.

**Spark grows with Dynamic Allocation.** The pipeline starts with one executor and asks for more as tasks back up; Kueue admits each step as a new slice of an [elastic workload](https://github.com/kubernetes-sigs/kueue/tree/main/keps/77-dynamically-sized-jobs). Spark's queue lists the Pis first, so the whole job runs there next to the data, the driver and up to six executors (what the Pis' free memory holds), and a full backfill takes 29 minutes. A growing job keeps the flavor it started on, because Kueue never splits a pod set across flavors, so the 4090 node is Spark's overflow: a second job that finds the Pis busy runs there, can borrow Trino's idle share, and does the same backfill in 12 minutes with 15 executors.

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

**Trino takes back only what it needs.** Without partial preemption, queries arriving while Spark is borrowing make Kueue evict the whole Spark application, which restarts from scratch. With [partial preemption (KEP-975)](https://github.com/kubernetes-sigs/kueue/tree/main/keps/975-partial-preemption), Kueue shrinks it instead: it removes the youngest executors, never the driver and never below the floor (`min-retained-count` above), and Spark's decommissioning moves their shuffle and cached blocks to the executors that stay. In tests on the 4090 node, Spark gave up executors one at a time, 30 seconds to a minute each, as KEDA asked for workers; the pipeline kept running and finished with identical tables, its replacement executors waiting, gated, until Trino was done. Kueue takes from the youngest pipeline first, down to its floor, then from the next, and only when every pipeline is at its floor does it fall back to evicting the youngest whole.

Both features are recent: Spark Dynamic Allocation under Kueue and partial preemption arrived in [Kueue v0.21](https://github.com/kubernetes-sigs/kueue/releases/tag/v0.21.0), the latter as an alpha feature behind the `PartialPreemption` gate. I am one of the authors of KEP-975, and several of my Dynamic Allocation fixes made it into Kueue 0.21 in November 2026; they run in my cluster.

**The daily run.** A Kubernetes CronJob at 12:30 UTC, after NOAA's daily update, runs the whole chain: an init container lands the day's raw files, then a small launcher creates the SparkApplication, which replaces the current year in bronze and the current decade in silver and rebuilds the gold tables ([`pipeline/25-daily.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/pipeline/25-daily.yaml)).

### Step 5: Notebooks with Spark Connect

The notebooks from Part 5 get Spark through [Spark Connect](https://spark.apache.org/docs/latest/spark-connect-overview.html), Spark's client-server interface: Spark runs in the cluster, and the notebook holds only a pure-Python client (`pip install pyspark-client`, no Java in the image). Each user gets a Spark Connect server of their own, started and stopped with their notebook server ([`install/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/notebooks/install)). A KubeSpawner hook creates it before the notebook server starts, a SparkApplication at Trino's priority, `interactive`, with its own LocalQueue in front of the lakehouse ClusterQueue and a Service, and sets `SPARK_REMOTE`, so `SparkSession.builder.getOrCreate()` connects with no address in the code. A second hook deletes it when the notebook server stops, including when the idle culler stops it after an hour. The spawn page gains one choice, the driver's memory: 2 GB on the Pis, or 4, 8 or 16 GB on the GPU node. Kueue checks quota, not whether a node can fit the pod, and a Pi has only a few GB free, so the larger drivers carry a node selector that rules out the Pis' flavor. The animated charts in the [Part 8a notebook](https://nbviewer.pradeepr.cloud/localfile/Private%20Cloud%208a.%20Animated%20Climate%20Charts%20with%20Plotly.ipynb) come from queries sent this way.

**Partial preemption, from a notebook.** An idle server holds only its driver, half a CPU; Dynamic Allocation starts executors when a query needs them and gives them back about three minutes after it ends. With a batch job holding all seven Pi CPUs, a notebook's query made Kueue shrink the job, gracefully, to its floor of one executor, and ran on the CPU that freed. Four executors is the cap on purpose: allowed six, more than partial preemption can free on the Pis, a notebook made Kueue evict the whole pipeline. Two details needed a workaround: Kueue 0.21 has no integration for the Spark Operator's `SparkConnect` resource, and spark-submit refuses the Connect server's main class in cluster mode on Kubernetes ("supported only for YARN"), so each server is Spark's Connect plugin inside a few lines of Python ([`spark-connect/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/spark-connect)).

**Why Spark Connect rather than a kernel gateway.** The usual way to wire notebooks to Spark has been a kernel gateway, in production mostly [Jupyter Kernel Gateway](https://github.com/jupyter-server/kernel_gateway): kernels run headless on a gateway server next to the cluster, so every Spark kernel's driver lives on the gateway host. [Jupyter Enterprise Gateway](https://github.com/jupyter-server/enterprise_gateway) launches each kernel remotely instead, for Spark on Kubernetes as a `spark-submit` in cluster mode, but in my experience it brought a lot of operational challenges. Both tie a Spark application to a kernel; Spark Connect separates the two, and the problems the gateways' issue trackers keep coming back to change shape:

| Problem | Kernel or Enterprise Gateway | Spark Connect here |
|---|---|---|
| Starting a kernel | an image pull, a spark-submit and a Spark context before the first cell; kernel start timeouts are a recurring report ([EG #600](https://github.com/jupyter-server/enterprise_gateway/issues/600), [#638](https://github.com/jupyter-server/enterprise_gateway/issues/638)) | a plain Python kernel, up in seconds; the user's Spark server is already running, and connecting took under a second |
| An idle notebook | holds its driver and executors until the kernel is culled, and culling loses the user's work ([KG #226](https://github.com/jupyter-server/kernel_gateway/issues/226)) | executors go back about three minutes after a query, cached ones after 30 idle minutes; the kernel and its Spark session stay |
| Spark outliving the kernel | driver and executor pods left running after a kernel switch ([EG #1167](https://github.com/jupyter-server/enterprise_gateway/issues/1167)) | the server lives exactly as long as the notebook server |
| A big post-processing step | needs a big driver, since the kernel is the driver | runs in the notebook pod, sized by its profile; the Spark driver's size is a menu choice, charged to the user's queue |
| Networking | ZMQ port ranges between gateway and kernels ([EG #347](https://github.com/jupyter-server/enterprise_gateway/issues/347)); open reports under a service mesh ([EG #1168](https://github.com/jupyter-server/enterprise_gateway/issues/1168)) | one gRPC port behind a Kubernetes Service, working through the Istio ambient mesh the lakehouse namespace is in |
| Images and upgrades | kernel images bundle the kernel, Spark and libraries, rebuilt for each Spark release ([EG #866](https://github.com/jupyter-server/enterprise_gateway/issues/866), [#522](https://github.com/jupyter-server/enterprise_gateway/issues/522)) | the client is a pip package matched to the server's Spark version; the notebook image is unchanged |
| A browser refresh or a dropped connection | goes back through the gateway; a restarted kernel can lose its channels ([EG #756](https://github.com/jupyter-server/enterprise_gateway/issues/756)) | JupyterLab reattaches to its own kernel; a query in flight reattaches (Spark 3.5 and later), and the Spark session lives on the server |
| Many notebooks | every kernel's traffic passes through the gateway; errors reported past about 200 notebooks ([EG #726](https://github.com/jupyter-server/enterprise_gateway/issues/726)) | no broker in between: each notebook talks to its own Spark server |

The trade-offs run the other way in two places: a gateway offers R and Scala kernels as well as Python, and a server per user costs a driver per active user, half a CPU and 2 GB here. A team that finds that too much can share one server, where a fair-scheduler pool and a cap on result size keep one query from holding up or overwhelming the rest.

**What comes next.** The Kueue community, which I am part of, is working on a native integration for the Spark Operator's `SparkConnect` resource ([kueue#20440](https://github.com/kubernetes-sigs/kueue/issues/20440)), so Kueue can apply quota to a Spark Connect server and its executors as one workload. Once it lands, the plugin workaround can go and the server can move to the operator's own resource.

With notebooks on the weather lakehouse, I retraced one of my best blog series, a two-part series from 2020 ([part 1](https://www.linkedin.com/pulse/visualizeanalyze-progression-covid-19-pradeep-reddy/), [part 2](https://www.linkedin.com/pulse/visualizeanalyze-progression-covid-19-part-2-pradeep-reddy/)) that I penned during the Covid lockdown, where I visualized the progression of Covid across the world's countries and the US states. I applied some of its ideas, animated bubble charts and animated maps, to the weather lakehouse, and discovered an anomaly: unusual warming across the US, most prominently in the Midwest and the central states. When I researched it, the connection became clear. The 1930s are the Dust Bowl decade in climate history, when temperatures across the US reached record highs. Unfortunately, I found the same alarming rise in the current decade, and in this data the 2020s run even warmer than the 1930s (Step 3).

With notebooks on the weather lakehouse, I retraced one of my best blog series, a two-part series from 2020 (part 1, part 2) that I penned during the Covid lockdown, where I visualized the progression of Covid across the world’s countries and the US states. I applied some of its ideas, animated bubble charts and animated maps, to the weather lakehouse, and discovered an anomaly: unusual warming across the US, most prominently in the Midwest and the central states. When I researched it, the connection became clear. The 1930s are the Dust Bowl decade in climate history, when temperatures across the US reached record highs. Unfortunately, I found the same alarming rise in the current decade, and in this data the 2020s run even warmer than the 1930s (Step 3). The racing bars held another surprise: New England has warmed the most. Over the last ten years its six states average 3.3 °F above their 1901-1930 average, against 1.7 °F for the rest of the contiguous US, and Rhode Island leads every state at 4.5 °F, with Massachusetts, New Hampshire and Vermont also in the top seven.

You can explore all the notebook visualizations at [nbviewer.pradeepr.cloud](https://nbviewer.pradeepr.cloud), where I host read-only versions of my notebooks.

![Demo: a notebook on the weather lakehouse, from the Lakehouse sidebar and SQL queries on Trino to the animated climate charts: the racing bars, the decade-by-decade bubbles, the station map and six dimensions at once](/mysite/public/files/private-cloud/Notebooks-Part8-394frames.gif)


### Step 6: DataHub for lineage and governance

The 2018 series had no answer to "where did this table come from?". [DataHub](https://datahub.pradeepr.cloud) does: a catalog of every dataset, job and dashboard, with lineage between them, and the governance on top: domains, data products, tags and owners. Its images are built for arm64, so it runs on the Pis, with a single-node OpenSearch and Kafka of its own and a database in the PostgreSQL that Superset already uses. One script installs it with sign-in through Dex, loads the metadata and sets up the governance; [`datahub/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/datahub) has the script and a README with each step:

```
$ ADMIN_LOGIN=<your GitHub login> datahub/install.sh
```

Three ingestion recipes read the Iceberg tables from RustFS's catalog, Trino's tables and views, and Superset's dashboards and charts. The Spark pipeline reports its own lineage while it runs, through DataHub's Spark listener, and one setting is easy to miss. By default the listener merges a whole Spark application into one job, and since the pipeline reads back the tables it writes, every table appeared upstream of itself. With `spark.datahub.coalesce_jobs: "false"` there is one job per write, and DataHub follows a dashboard back through the layers to the raw files:

![Demo: DataHub after the GitHub sign-in, following the lineage from the raw NOAA files through bronze and silver to the gold tables, then the data product and the domain](/mysite/public/files/private-cloud/DataHub-Part8-372frames.gif)

The weather data sits in the domain *Reference Data › Climate and Weather*, every table carries its layer as a tag (`raw`, `bronze`, `silver`, `gold`), and the gold tables with the Central Park view form one data product, *NOAA GHCN-Daily (US HCN)*: the thing to hand to someone who wants the data without the pipeline behind it.

Both sites sit behind the same GitHub sign-in at Envoy Gateway as the other consoles ([`gateway/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/gateway)). The one exception is the public dashboards: [dashboards.pradeepr.cloud](https://dashboards.pradeepr.cloud) has no sign-in, and two locks keep them read-only. Envoy routes only the paths the three dashboards use, so SQL Lab, Explore and the Central Park dashboard don't exist there, and the chart-data requests, the only ones that reach Trino, are rate limited. Inside Superset, anonymous visitors get a Public role that can read these three dashboards and their datasets and nothing else ([`superset/public-role.py`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-8/superset/public-role.py)).

### Whats next
* Retire MinIO once RustFS has run the website for a while: the tenant, its operator and its Longhorn volumes.
* Build the AI store and enable AI Training and Inference: the models and datasets buckets, and per-user keys for the notebooks.