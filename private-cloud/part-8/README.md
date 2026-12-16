# Private Cloud, Part 8: tracing the trails of a 2018 data lake on a modern lakehouse

Files for Part 8, which rebuilds the 2018 series *Embrace Choice: Curate and Analyze NOAA Weather Dataset using Big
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
| [`noaa/`](noaa/) | landing the raw NOAA files, and the PySpark job that curates them into three Iceberg tables |
| [`trino/`](trino/) | Trino with the same catalog, the Central Park view, and the five questions from 2018 |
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
kubectl apply -f spark/kueue-queues.yaml          # ClusterQueue lakehouse (8 CPUs, 16 GiB), LocalQueue spark
```

## 3. The NOAA job

```sh
kubectl apply -f noaa/10-ingest-raw.yaml          # 1,218 station files, 2.6 GB, into s3://noaa-raw (about 2.5 min)
kubectl -n lakehouse create configmap noaa-jobs --from-file=noaa/noaa_curate.py
kubectl apply -f noaa/20-noaa-curate.yaml         # about 20 min with a driver and 3 executors of 2 cores
```

Spark 4.1.4 with Iceberg 1.12.0. S3A reads the raw text: `hadoop-aws:3.4.2` without its 600 MB AWS SDK bundle,
plus `s3-transfer-manager` and `apache-client` at the SDK version of `iceberg-aws-bundle` (2.54.17).

## 4. Trino

```sh
helm repo add trino https://trinodb.github.io/charts
helm install trino trino/trino --version 1.45.0 -n lakehouse -f trino/trino-values.yaml
kubectl -n lakehouse exec -i deploy/trino-coordinator -- trino < trino/10-view-central-park.sql
kubectl -n lakehouse exec -i deploy/trino-coordinator -- trino --output-format TSV < trino/20-extremes.sql
```

## 5. Superset

```sh
kubectl -n lakehouse create secret generic lakehouse-postgres --from-literal=postgres="$(openssl rand -hex 16)"
kubectl apply -f superset/postgres.yaml -f superset/valkey.yaml
superset/create-db.sh superset
helm repo add superset https://apache.github.io/superset
superset/install-superset.sh                      # generates the secret key and admin password into a Secret
# then, inside the Superset pod: the Trino database, the dataset, three charts and the dashboard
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
