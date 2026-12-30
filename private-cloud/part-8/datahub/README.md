# DataHub: lineage and governance for the lakehouse

DataHub v1.10.0 (chart 1.1.16) in namespace `datahub`, on the Raspberry Pis. It catalogs every dataset, job and
dashboard of the lakehouse, with the lineage between them, and the governance on top: a domain, layer tags and a data
product. Sign-in is GitHub through Dex, like the other consoles.

```sh
ADMIN_LOGIN=<your GitHub login> ./install.sh      # everything, once (about 15 minutes)
./install.sh ingest                                 # re-read the metadata (after new tables, views or dashboards)
./install.sh govern                                 # domains, tags, data product (after the pipeline has run)
```

Every step skips what already exists, so the script is safe to re-run. It prints no credential and writes none to a file.

## What the script does

| Step | What | Files |
|---|---|---|
| 1 | Namespace `datahub`, in the Istio ambient mesh | |
| 2 | DataHub's search index and change log, instead of its prerequisites chart: single-node OpenSearch 2.19 (1 GB heap) and single-node Kafka 4 in KRaft mode (no ZooKeeper; DataHub serves the schema registry itself) | `10-opensearch.yaml`, `20-kafka.yaml` |
| 3 | A database `datahub` in the PostgreSQL that Superset uses, password into Secret `datahub/datahub-postgres` | `../superset/create-db.sh` |
| 4 | The Dex client's secret: a new key `datahub` in Secret `auth/dex-clients` and a copy in `datahub/datahub-oidc`, then a Dex restart | |
| 5 | The chart, with ClusterIP Services (its default, LoadBalancer, takes a LAN address from MetalLB) and OIDC sign-in, the user name being the GitHub login | `datahub-values.yaml` |
| 6 | A one-year API token, Secret `datahub-token` in `lakehouse` (ingestion, Spark listener) and `datahub` | `datahub-admin.sh token` |
| 7 | DataHub's Admin role for `ADMIN_LOGIN` (skipped when unset) | `datahub-admin.sh admin` |
| 8 | Ingestion, as a Job: the Iceberg tables from RustFS's catalog, Trino's tables and views (linked to their Iceberg siblings), Superset's dashboards, charts and datasets (linked to their Trino tables) | `ingestion/` |
| 9 | Governance: domain *Reference Data › Climate and Weather* on every weather asset, tags `raw`/`bronze`/`silver`/`gold`, and the gold tables as the data product *NOAA GHCN-Daily (US HCN)* | `datahub-admin.sh govern` |

The API calls (steps 6, 7, 9) run in a short-lived alpine pod in the namespace, next to DataHub's metadata service.

## Before you run it

- **PostgreSQL, Trino and Superset** from the earlier steps, and the Secret `lakehouse/lakehouse-s3` (the catalog key).
- **Dex's client entry.** Add DataHub to Dex's `staticClients`, and the secret to the Dex container's env (the
  script creates the key):

  ```yaml
  staticClients:
    - id: datahub
      name: DataHub
      secretEnv: DEX_CLIENT_DATAHUB
      redirectURIs: [https://datahub.pradeepr.cloud/callback/oidc]
  # Dex Deployment env:
  #   - name: DEX_CLIENT_DATAHUB
  #     valueFrom: {secretKeyRef: {name: dex-clients, key: datahub}}
  ```

- **The route.** `datahub.pradeepr.cloud` is a listener on the Envoy Gateway with a certificate ([`../gateway/`](../gateway/)).

## Lineage from Spark

The pipeline ([`../pipeline/`](../pipeline/)) reports its lineage while it runs, through DataHub's Spark listener
([docs](https://docs.datahub.com/docs/metadata-integration/java/acryl-spark-lineage)), with the token from
`lakehouse/datahub-token`. Beyond the listener itself, three settings matter:

```yaml
spark.extraListeners: datahub.spark.DatahubSparkListener
spark.datahub.metadata.dataset.hivePlatformAlias: iceberg   # catalog tables meet the ones from the Iceberg source
spark.datahub.coalesce_jobs: "false"                        # one job per write, not one for the whole run
spark.datahub.metadata.dataset.materialize: "true"          # the raw S3 files become datasets too
```

By default the listener merges a whole Spark application into one job with every input and every output. The
pipeline reads back the tables it writes, so each table then appeared upstream of itself. With one job per write,
DataHub walks from a Trino view back through the layers to the raw files (as it was until 2026-12-30;
`central_park_daily` is a gold table now, so its lineage starts at the pipeline's Spark job instead):

```
view       trino      lake.noaa_gold.central_park_daily
  table      trino      lake.noaa_silver.daily_weather
    table      iceberg    noaa_silver.daily_weather
      job        spark      overwrite_by_expression.lake_noaa_silver_daily_weather
        table      iceberg    noaa_bronze.observations
          job        spark      overwrite_by_expression.lake_noaa_bronze_observations
            files      s3         noaa-raw/ghcnd_hcn, noaa-raw/by_year/..., ghcnd-stations.txt
```

Run `./install.sh govern` once after the pipeline's first run: the raw S3 datasets and Spark jobs exist only from then.

## Notes

- The Spark listener prints its configuration, token included, in the driver log. Rotate the token if driver logs are
  shared, or switch the listener to the Kafka emitter (`spark.datahub.emitter=kafka`), which needs no token.
- The Superset recipe signs in with Superset's `admin` password (database login, still accepted by the REST API with
  OAuth sign-in on).
- DataHub's AI/MCP service is on (the chart's default, `global.datahub.ai.enabled`).
- Uninstall: `helm uninstall datahub -n datahub`, then `kubectl delete namespace datahub` (OpenSearch's and Kafka's
  volumes go with it) and `DROP DATABASE datahub` in PostgreSQL.
