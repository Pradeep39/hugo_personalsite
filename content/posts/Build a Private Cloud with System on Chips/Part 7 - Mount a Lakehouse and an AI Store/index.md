---
title: "Part 7 - Mount a Lakehouse and an AI Store"
date: 2026-12-15
description: "Move a private cloud from MinIO to RustFS and build an Apache Iceberg lakehouse on its REST catalog with Spark, plus an AI store."
draft: false
menu:
  sidebar:
    name: "Part 7 - Mount a Lakehouse and an AI Store"
    identifier: mounting-a-lakehouse-and-an-ai-store-on-a-new-object-store
    parent: private-cloud
    weight: 20
tags: ["Kubernetes", "Raspberry Pi", "Private Cloud", "Homelab", "RustFS", "Apache Iceberg", "Apache Spark", "Lakehouse"]
categories: ["Private Cloud"]
images: ["hero.png"]
---

The earlier parts built a private cloud on palm sized Raspberry Pis and kept its traffic post-quantum ready. Everything that needs to be stored as files, from this website to the notebooks' datasets, lives in one place: an S3-compatible object store. This part replaces that object store, and then builds two things on top of the new one: a **lakehouse**, Apache Iceberg tables that Spark writes and any Iceberg engine can query, and an **AI store** for the datasets and model files that the JupyterHub notebooks from [Part 5]({{< relref "posts/Build a Private Cloud with System on Chips/Part 5 - Notebooks with Kueue/index.md" >}}) read and write.

### Why a new object store

The private cloud has run MinIO since [Part 3]({{< relref "posts/Build a Private Cloud with System on Chips/Part 3 - Object Storage/index.md" >}}). It still works, but its community edition has stopped moving: the images can no longer be pulled anonymously, the community edition stopped publishing images in October 2025, and its repository was archived in April 2026. The Apache Iceberg project ran into exactly this in its own CI and [moved its integration tests to RustFS](https://github.com/apache/iceberg/issues/18246) across the Java, Python, Rust, Go and C++ implementations.

[RustFS](https://rustfs.com/) is an S3-compatible object store written in Rust, released under Apache 2.0, with 1.0 out since September 2026. On one of the Pis it is light: in a short trial with 2,000 website-like objects, it used 16 MiB of memory at rest and peaked at 137 MiB under load, against 100 to 165 MiB at rest for each of the six MinIO servers. It is also young, and its issue tracker has a few open bugs worth watching, so MinIO stays in place, untouched, until everything has moved and proven itself.

### Step 1: Local disks for the object store

RustFS protects data itself, by erasure coding every object across its servers, so it should sit on plain local disks rather than on Longhorn, which would replicate every block a second time over the network. [local-path-provisioner](https://github.com/rancher/local-path-provisioner) turns a volume claim into a directory on the node that runs the pod:

```
$ kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.39/deploy/local-path-storage.yaml
```

Its default storage class deletes the data when a claim is deleted. For an object store, a second class keeps it instead, so a mistaken `helm uninstall` can never wipe the objects:

```
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: rustfs-local
provisioner: rancher.io/local-path
volumeBindingMode: WaitForFirstConsumer
reclaimPolicy: Retain
```

```
$ kubectl apply -f storageclass-rustfs-local.yaml
```

### Step 2: A namespace in the mesh, and credentials

The namespace joins the Istio ambient mesh from [Part 6]({{< relref "posts/Build a Private Cloud with System on Chips/Part 6 - Post-Quantum Ready/index.md" >}}) before any pod starts, so the traffic between the RustFS servers is mutual TLS with a post-quantum key exchange from the first byte. The root credentials are generated on the spot and only ever live in a Kubernetes Secret:

```
$ kubectl create namespace rustfs
$ kubectl label namespace rustfs istio.io/dataplane-mode=ambient
$ kubectl -n rustfs create secret generic rustfs-credentials \
    --from-literal=RUSTFS_ACCESS_KEY="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20)" \
    --from-literal=RUSTFS_SECRET_KEY="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 40)"
```

### Step 3: Install RustFS across six Pis

RustFS runs in distributed mode on the same six workers as MinIO, one server per Pi. Each server gets one drive: RustFS refuses to start with several drives on the same physical disk (`local erasure endpoints must use distinct physical disks`), so on Pis with one NVMe disk each, one drive per node is the right layout. The GPU node stays out: it is on Wi-Fi, and erasure coding sends a piece of every read and write to every server.

```
replicaCount: 6
drivesPerNode: 1
mode:
  distributed:
    enabled: true
secret:
  existingSecret: rustfs-credentials
storageclass:
  name: rustfs-local
  dataStorageSize: 100Gi
  logStorageSize: 1Gi
ingress:
  enabled: false
affinity:
  podAntiAffinity:
    enabled: true
    topologyKey: kubernetes.io/hostname
  nodeAffinity:
    requiredDuringSchedulingIgnoredDuringExecution:
      nodeSelectorTerms:
      - matchExpressions:
        - {key: kubernetes.io/hostname, operator: In, values: [worker01, worker02, worker03, worker04, worker05, worker06]}
```

```
$ helm repo add rustfs https://charts.rustfs.com
$ helm install rustfs rustfs/rustfs --version 1.0.7 -n rustfs -f rustfs-values.yaml --wait
$ kubectl -n rustfs get pods -o wide
NAME       READY   STATUS    RESTARTS   NODE
rustfs-0   1/1     Running   0          worker01
rustfs-1   1/1     Running   0          worker05
rustfs-2   1/1     Running   0          worker04
rustfs-3   1/1     Running   0          worker02
rustfs-4   1/1     Running   0          worker06
rustfs-5   1/1     Running   0          worker03
```

#### Checking that it works

All three health endpoints answer `200`, and a round trip from a pod in the mesh, with a small object and a 24 MiB multipart upload, came back byte for byte identical.

For the first forty seconds, the logs are full of warnings such as `Remote disk operation returned network-like error` and `volume not found`. That is the six servers starting in parallel and finding peers whose drives are not formatted yet; once all six are up, the warnings stop.

### Step 4: Publish RustFS through Envoy Gateway

Two hostnames make RustFS reachable from outside the cluster, both through the Envoy Gateway from [Part 4]({{< relref "posts/Build a Private Cloud with System on Chips/Part 4 - Gateway API/index.md" >}}): `rustfs.pradeepr.cloud` for the S3 API and `rustfs.console.pradeepr.cloud` for the web console, each a CNAME to `pradeepr.cloud` at the DNS provider.

* The certificates come from Let's Encrypt, through a namespaced Issuer in `rustfs` that answers the HTTP-01 challenge on the Gateway's plain HTTP listener, exactly like the ones for MinIO.
* The Gateway gets one HTTPS listener per hostname.
* The S3 API is open, because every S3 request carries its own signature and RustFS checks it. The console sits behind the same GitHub sign-in as the MinIO console, through oauth2-proxy and Dex from Part 5.

One script applies it all, in order, and adds the listeners and two one-line edits to existing objects only when they are missing:

```
$ ./publish-rustfs.sh
```

Both listeners report `Programmed`, and each hostname answers the way it should: an S3 request without a signature to `rustfs.pradeepr.cloud` gets `403 AccessDenied`, `/health` returns `200`, and the console redirects to the GitHub sign-in. (Step 6 later sends a browser that opens `rustfs.pradeepr.cloud` to the blog's home page.) The certificates, listeners, routes and script are in [gateway/README.md](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-7/gateway/README.md).

### Step 5: Single sign-on for the console

The gateway already asks for a GitHub sign-in, and MinIO's console used to ask again with a form of its own. RustFS signs in through any OpenID Connect provider, so its console uses the same GitHub identity through Dex: RustFS reads the GitHub login from Dex's `preferred_username` claim and grants the RustFS policy of the same name, created with [`rc`](https://github.com/rustfs/cli), RustFS's own command-line client. Opening `https://rustfs.console.pradeepr.cloud` now takes one GitHub sign-in and no login form. The manifests, commands and scripts are in [console-sso/README.md](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-7/console-sso/README.md).

![The RustFS console after one GitHub sign-in: no login form, the buckets, then the S3 Tables view of the built-in Iceberg REST catalog](rustfs-console-sso.gif)

### Step 6: Move this website to RustFS

This website is a Hugo site served straight out of a bucket. Its bucket was copied to RustFS with `rc mirror` and verified object by object against MinIO, the site manager got its own key limited to that bucket and now publishes with `rc mirror` too, and the website's route at the gateway now points to RustFS. MinIO's copy stays untouched, so the way back is one line in that route. The details are in [website-migration/README.md](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-7/website-migration/README.md).

### Step 7: An Iceberg catalog, built in

An Iceberg table needs a catalog that records which metadata file is its current version. RustFS has one built in: its table catalog is in preview, but it is fully functional and speaks the standard [Iceberg REST catalog spec](https://iceberg.apache.org/rest-catalog-spec/) at `/iceberg/v1`, so there is no Polaris, Nessie or Hive metastore to run beside it. The `v1` in that path, also shown on the console's Iceberg REST Catalog page, is the version of the REST protocol, not of the tables: the tables themselves are Iceberg format version 2, the default for new tables since Iceberg 1.4. A bucket becomes a warehouse with one command, and the lakehouse gets its own key, limited to two buckets ([`catalog/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/catalog)):

```
$ rc admin table warehouse enable rustfs/lakehouse
$ rc table namespace create lake/lakehouse/noaa_bronze
```

Requests are signed with SigV4 like any S3 call, so `curl` is enough to look around, and an unsigned request is refused:

```
$ S3="--aws-sigv4 aws:amz:us-east-1:s3 --user $AWS_ACCESS_KEY_ID:$AWS_SECRET_ACCESS_KEY"
$ curl -s $S3 http://rustfs-svc.rustfs.svc:9000/iceberg/v1/lakehouse/namespaces
{"namespaces": [["noaa_bronze"], ["noaa_silver"], ["noaa_gold"]]}
$ curl -s -o /dev/null -w '%{http_code}\n' http://rustfs-svc.rustfs.svc:9000/iceberg/v1/lakehouse/namespaces
403
```

The catalog keeps table metadata under a reserved `.rustfs-table/` prefix that plain S3 calls cannot touch, and it guards the data files with permissions of its own: writing into a table that already exists needs `admin:SetTableMetadata`. Its commits are strict too: it refuses `CREATE OR REPLACE` of an existing table and an overwrite of a table that has no snapshot yet, so jobs create each table once, append the first time and overwrite after that. `rc table show`, `rc table snapshot list` and `rc table metadata show` read the same API from the command line.

### Step 8: Ingest and curate with Spark on Iceberg

The lakehouse's first dataset is an old friend: NOAA's daily weather history for the US Historical Climatology Network, which I curated with Hive, Spark and Presto in a [2018 series](https://www.linkedin.com/pulse/embrace-choice-curate-analyze-noaa-weather-dataset-using-alla/). This time the data flows through layers, so every number can be traced back to the file it came from, and a daily refresh touches only what changed ([`pipeline/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/pipeline)).

The [Kubeflow Spark Operator](https://github.com/kubeflow/spark-operator) runs the jobs, and Kueue from Part 5 admits them ([`spark/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/spark)). [`ingest.sh`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/pipeline/ingest.sh) lands NOAA's files in `s3://noaa-raw` unchanged, under the dataset version NOAA stamps on every update, so no load is ever overwritten: a one-time backfill of the HCN archive (1,218 station files, 2.6 GB of fixed-width text), then one 134 MB file a day for the current year. [`noaa_pipeline.py`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/pipeline/noaa_pipeline.py) turns them into three namespaces in the catalog:

| Layer | Table | Rows | Holds |
|---|---|---|---|
| bronze | `noaa_bronze.observations` | 274,369,026 | every observation as NOAA published it, with source file, NOAA version and load time |
| silver | `noaa_silver.daily_weather` | 48,234,082 | one row per station and day, only values that passed NOAA's quality checks |
| gold | `dim_station`, `station_monthly`, `state_annual` | 1,218 / 1,593,239 / 6,501 | stations, monthly climate with 1991–2020 normals and anomalies, state by year |

The job uses Spark Dynamic Allocation: it starts with one executor and asks for more as tasks back up, and Kueue admits each step as a new slice of an elastic workload. It runs on the Pis, next to the data, with the driver and up to six executors, which is what their free memory holds; the full backfill takes 29 minutes, and the daily run replaces only the current year in bronze and the current decade in silver. The GPU node is Spark's overflow, and how Kueue lets Spark borrow capacity from Trino there, and hands it back, is the subject of Part 8.

### Step 9: An AI store on the same object store

The same RustFS will also be the private cloud's AI store, for the two kinds of data that machine learning moves around:

* **Open model weights.** Models downloaded once from Hugging Face, such as Llama, Qwen or Mistral checkpoints in safetensors format, stored in a `models` bucket and versioned by name and revision, so the notebooks and the RTX 4090 node load them from the LAN instead of the internet.
* **Training and inference data.** Raw files as objects (images, audio, text corpora) and curated features as Iceberg tables in the same catalog, read in the notebooks with PyIceberg, with snapshots that pin exactly which version of a dataset a model was trained on.

Each JupyterHub user from Part 5 will get a key limited to their own prefix plus read-only access to the shared models and datasets, so a notebook can fine-tune or serve a model on the GPU node without credentials that reach the rest of the store.

### What comes next

* Done on December 25, 2026: retire MinIO, the tenant, its operator and its Longhorn volumes (see the addendum below).
* Part 8, coming next: analytics and BI on the lakehouse with Trino and Superset, Trino and Spark sharing the cluster through Kueue, and lineage in DataHub.
* Build the AI store: the `models` and `datasets` buckets, and per-user keys for the notebooks.

### Addendum (December 25, 2026): MinIO retired

RustFS has served this website since December 15 and holds the lakehouse, so MinIO is gone, as planned under What comes next. Before anything was removed, every bucket was compared with RustFS: no object existed only in MinIO, and a final archive of its 1,978 objects is kept offline. Then, in this order:

* The old address, `minio.pradeepr.cloud`, which had served the same pages from RustFS since Step 6, became a permanent (301) redirect to the same path on `rustfs.pradeepr.cloud`, so old links still work and search engines see one address instead of two.
* The console went: its route, certificate, gateway listener and Dex client.
* The tenant's Helm release, then its 12 Longhorn volumes. Their storage class keeps a volume after its claim is deleted (reclaim policy Retain), so the PVs and the Longhorn volumes had to be deleted too, which freed about 14 GiB of disk across the two replicas and 120 GiB of Longhorn's reservations.
* The MinIO operator, its CRDs and its namespace.

The `myminio` namespace stays: the site manager that edits and publishes this website lives there.
