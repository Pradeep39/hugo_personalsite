# Private Cloud, Parts 7 and 8: a lakehouse on RustFS, then analytics and BI with Trino and Superset

Files for Part 7 (the Iceberg catalog and the Spark pipeline: `catalog/`, `spark/`, `pipeline/`) and Part 8 (analytics and BI: `trino/`, `keda/`, `superset/`, `kueue/`, `datahub/`, `gateway/`), which together rebuild the 2018 series *Embrace Choice: Curate and Analyze NOAA Weather Dataset using Big
Data Engines Hive/Spark & Presto*
([part 1](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla/),
[part 2](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-1),
[part 3](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla-2))
on the private cloud. Apache Iceberg tables sit in RustFS's built-in catalog, PySpark curates them, Trino queries
them, Superset charts them and DataHub tracks their lineage. Everything runs on the six Raspberry Pi workers, in
namespaces `lakehouse` and `datahub`.

| Folder | What it covers |
|---|---|
| [`catalog/`](catalog/) | turning a RustFS bucket into an Iceberg warehouse, and a key for Spark and Trino |
| [`spark/`](spark/) | the Kubeflow Spark Operator, and Kueue's SparkApplication integration and queue |
| [`pipeline/`](pipeline/) | the lakehouse pipeline: version-stamped raw landing, then bronze, silver and gold Iceberg tables, backfill once and daily after |
| [`noaa/`](noaa/) | the first, one-job version that mirrors the 2018 recipe (kept for comparison) |
| [`trino/`](trino/) | Trino with the same catalog, workers scaled 0..4 by KEDA, the Central Park view, the five questions |
| [`keda/`](keda/) | KEDA, which scales the Trino workers from the coordinator's own metrics |
| [`kueue/`](kueue/) | one Kueue cohort for Trino and Spark: flavors, priorities, Dynamic Allocation, partial preemption |
| [`superset/`](superset/) | PostgreSQL, Valkey and Superset (SQL Lab, the dashboard, Dex sign-in) |
| [`datahub/`](datahub/) | DataHub with its own OpenSearch and Kafka, the ingestion recipes and Spark lineage |
| [`gateway/`](gateway/) | certificates, routes and the GitHub sign-in for superset. and datahub.pradeepr.cloud |

Scripts read credentials from Kubernetes Secrets or environment variables; none is stored in a file.

## 1. The catalog

```sh
kubectl create namespace lakehouse
kubectl label namespace lakehouse istio.io/dataplane-mode=ambient kueue-managed=true
catalog/setup-catalog.sh          # needs rc, the root key and the new lakehouse key in the environment
```

RustFS 1.0.7's catalog has three rules that shape everything below:

1. Writing data files into a table that already exists needs `admin:SetTableMetadata` on the table
   ([`policy-lakehouse.json`](catalog/policy-lakehouse.json)). The first write into a new table works without it.
2. `CREATE OR REPLACE TABLE` on an existing table fails with `row-level snapshot operation requires a parent snapshot`.
3. So does an overwrite of a table that has no snapshot yet. The job appends on the first load and overwrites after.

## 2. Spark Operator and Kueue

```sh
helm repo add spark-operator https://kubeflow.github.io/spark-operator
helm install spark-operator spark-operator/spark-operator --version 2.6.1 -n spark-operator --create-namespace \
  -f spark/spark-operator-values.yaml
# merge spark/kueue-values-spark.yaml into the Kueue values from Part 5, then:
helm upgrade kueue oci://registry.k8s.io/kueue/charts/kueue --version 0.21.0 -n kueue-system -f kueue-values.yaml
kubectl apply -f kueue/kueue-cohort.yaml          # cohort lakehouse: ClusterQueues trino + lakehouse, see kueue/README.md
```

## 3. The pipeline: raw, bronze, silver, gold

```sh
kubectl -n lakehouse create configmap noaa-pipeline --from-file=pipeline/ingest.sh --from-file=pipeline/noaa_pipeline.py
kubectl apply -f pipeline/10-ingest.yaml           # backfill Job + daily CronJob (12:30 UTC)
kubectl apply -f pipeline/20-pipeline.yaml         # backfill SparkApplication + daily ScheduledSparkApplication (13:30 UTC)
```

| Layer | Table | Rows (2026-12-16) | What it holds |
|---|---|---|---|
| raw | `s3://noaa-raw/{ghcnd_hcn,by_year,reference}/version=<NOAA version>/` | 1,218 files + 1 CSV | NOAA's files, unchanged; every version kept |
| bronze | `noaa_bronze.observations` | 274,369,026 | every observation as published, with source, NOAA version and load time; `years(obs_date)` |
| silver | `noaa_silver.daily_weather` | 48,234,082 | one row per station-day, only values that passed NOAA's quality checks, °C/°F, mm/in |
| gold | `noaa_gold.dim_station` | 1,218 | station, state, location, years of record |
| gold | `noaa_gold.station_monthly` | 1,593,239 | monthly means, extremes, hot/frost days, rain, snow, 1991-2020 normals and anomalies |
| gold | `noaa_gold.state_annual` | 6,501 | state-year anomaly, precipitation against normal, hot days |

The backfill reads the whole HCN archive (about 30 min with four 1-core executors). The daily run re-lands only NOAA's
current-year file (`by_year/<year>.csv.gz`, every station worldwide, filtered to HCN) and replaces bronze's current year
and silver's current decade with `overwritePartitions()`, then rebuilds gold. It skips a NOAA version it already has.
Spark ignores files whose names start with `_`, hence `latest.txt` rather than `_latest` for the version marker.

## 4. Trino

```sh
helm repo add trino https://trinodb.github.io/charts
helm install keda kedacore/keda --version 2.21.2 -n keda --create-namespace -f keda/keda-values.yaml
kubectl apply -f trino/keda-trigger-auth.yaml
helm install trino trino/trino --version 1.45.0 -n lakehouse -f trino/trino-values.yaml
kubectl -n lakehouse exec -i deploy/trino-coordinator -- trino < trino/10-view-central-park.sql
kubectl -n lakehouse exec -i deploy/trino-coordinator -- trino --output-format TSV < trino/20-extremes.sql
```

Only the coordinator (1 GiB heap) stays up. A query that finds no worker waits for one, which raises Trino's
`ClusterSizeMonitor_RequiredWorkers` gauge; KEDA reads it from `/metrics` (with `X-Trino-User`, sent through the
metrics-api scaler's `apiKey` header mode) and starts a worker. Running and queued queries keep 1 worker per 2 queries,
up to 4, and five minutes after the last query the workers go back to zero. Trino and Superset prefer the GPU node
(amd64, 64 GiB) and fall back to the Pis; Superset's Celery worker needs `--concurrency=2` there, or it starts 32.

## 5. Superset

```sh
kubectl -n lakehouse create secret generic lakehouse-postgres --from-literal=postgres="$(openssl rand -hex 16)"
kubectl apply -f superset/postgres.yaml -f superset/valkey.yaml
superset/create-db.sh superset
helm repo add superset https://apache.github.io/superset
superset/install-superset.sh                      # generates the secret key and admin password into a Secret
# then, inside the Superset pod: the Trino database, the dataset, three charts and the dashboard
# and the climate dashboards on the gold tables (US climate since 1895, Weather by location, On this day):
{ printf 'PW = "%s"\n' "$(kubectl -n lakehouse get secret superset-app -o jsonpath='{.data.admin-password}' | base64 -d)"; \
  cat superset/build-climate-dashboards.py; } | kubectl -n lakehouse exec -i deploy/superset -c superset -- python -
```

Sign-in goes through Dex (client `superset`, Secret `lakehouse/superset-oidc`); the image needs `authlib` for that.
The REST API keeps password login for `admin`, which DataHub's Superset ingestion uses.

## 6. DataHub

```sh
kubectl create namespace datahub && kubectl label namespace datahub istio.io/dataplane-mode=ambient
kubectl apply -f datahub/10-opensearch.yaml -f datahub/20-kafka.yaml
superset/create-db.sh datahub                     # copy the password into Secret datahub/datahub-postgres
helm repo add datahub https://helm.datahubproject.io
helm install datahub datahub/datahub --version 1.1.16 -n datahub -f datahub/datahub-values.yaml
kubectl -n lakehouse create configmap datahub-recipes --from-file=datahub/ingestion/ --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f datahub/ingestion/ingest-job.yaml
```

- The chart's Services default to `LoadBalancer`; the values set `ClusterIP` so they don't take MetalLB addresses.
- The Spark job reports lineage with `spark.extraListeners=datahub.spark.DatahubSparkListener` and needs
  `spark.datahub.metadata.dataset.hivePlatformAlias=iceberg`, or its tables never meet the ones from the Iceberg source.
- The listener prints its configuration, token included, in the driver log.

## 7. Gateway

Add `https-superset` and `https-datahub` listeners to the Gateway (like the RustFS ones in Part 7), add the two
namespaces to the oauth2-proxy ReferenceGrant and the listeners to the sign-in return policy, then:

```sh
kubectl apply -f gateway/lakehouse-uis.yaml
```
