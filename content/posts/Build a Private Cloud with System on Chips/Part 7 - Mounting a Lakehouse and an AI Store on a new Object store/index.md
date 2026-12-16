---
title: "Part 7 - Mounting a Lakehouse and an AI Store on a new Object store"
date: 2026-12-15
description: "Build a personal private cloud with palm sized system on chips (SoCs)"
draft: true
menu:
  sidebar:
    name: "Part 7 - Mounting a Lakehouse and an AI Store on a new Object store"
    identifier: mounting-a-lakehouse-and-an-ai-store-on-a-new-object-store
    parent: private-cloud
    weight: 20
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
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

The gateway already asks for a GitHub sign-in before the console loads, and MinIO's console then asks again with a login form of its own. RustFS can sign in through any OpenID Connect provider, so its console can use the same GitHub identity through Dex:

* Dex gets a client for the console, allowed to send people back only to the console's own callback.
* RustFS gets its OpenID settings through the Helm values. It reads the `preferred_username` claim, which Dex fills with the GitHub login, and grants the RustFS policy of the same name, so a GitHub account without a matching policy can sign in but gets no access.
* That policy, named after my GitHub login with the rules of the built-in `consoleAdmin`, is created with [`rc`](https://github.com/rustfs/cli), RustFS's own command-line client; MinIO's `mc` is archived.
* At the gateway, the console's bare hostname starts the sign-in directly, and a cookie keeps each browser on one RustFS server, because a sign-in's state lives on the server that started it.

Opening `https://rustfs.console.pradeepr.cloud` now takes one GitHub sign-in, and the console opens without a login form. The full walk-through, with every manifest, command and script, is in [console-sso/README.md](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-7/console-sso/README.md).

### Step 6: Move this website to RustFS

This website is a Hugo site published into a bucket and served straight out of it. It moved in four steps, with MinIO left untouched as the fallback:

* The site manager that publishes the site gets its own RustFS access key, allowed only on the website's bucket, and visitors keep the same anonymous read-only access they had.
* The bucket is copied with `rc mirror` and checked three ways: `rc du` shows 1,044 objects and 363.93 MiB on both sides, `rc diff -r` reports `1044 same, 0 different`, and a script that fetched every object anonymously from both stores found identical bytes and content types for all 1,044.
* At the gateway, the website's route moves its backend to RustFS, `pradeepr.cloud` now redirects to `rustfs.pradeepr.cloud`, and `minio.pradeepr.cloud` keeps working for existing links, served from RustFS as well. Envoy's access log confirmed that every request after the switch was answered by RustFS.
* The site manager now publishes with `rc mirror` too, through a new deploy type in its code, tested with a dry-run publish and a test upload of every kind of file the site contains.

The way back is one line: the route's backend returns to MinIO, whose copy of the site is still there. Every policy, route, command and script is in [website-migration/README.md](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-7/website-migration/README.md).

### Step 7: An Iceberg catalog, built in

An Iceberg table needs a catalog that records which metadata file is its current version. RustFS has one built in: its table catalog is in preview, but it is fully functional and speaks the standard [Iceberg REST catalog spec](https://iceberg.apache.org/rest-catalog-spec/) at `/iceberg/v1`, so there is no Polaris, Nessie or Hive metastore to run beside it. A bucket becomes a warehouse with one command, and the lakehouse gets its own key, limited to two buckets ([`catalog/`](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-8/catalog)):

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

The job uses Spark Dynamic Allocation: it starts with one executor and asks for more as tasks back up, up to 15 on the GPU node, and Kueue admits each step as a new slice of an elastic workload. The full backfill takes 12 minutes there, against 32 minutes on four Pi executors; the daily run replaces only the current year in bronze and the current decade in silver. How Kueue lets Spark borrow capacity from Trino, and hands it back, is part of [Part 8]({{< relref "posts/Build a Private Cloud with System on Chips/Part 8 - Analytics and BI with Trino and Superset/index.md" >}}).

### Step 9: An AI store on the same object store

The same RustFS will also be the private cloud's AI store, for the two kinds of data that machine learning moves around:

* **Open model weights.** Models downloaded once from Hugging Face, such as Llama, Qwen or Mistral checkpoints in safetensors format, stored in a `models` bucket and versioned by name and revision, so the notebooks and the RTX 4090 node load them from the LAN instead of the internet.
* **Training and inference data.** Raw files as objects (images, audio, text corpora) and curated features as Iceberg tables in the same catalog, read in the notebooks with PyIceberg or DuckDB, with snapshots that pin exactly which version of a dataset a model was trained on.

Each JupyterHub user from Part 5 will get a key limited to their own prefix plus read-only access to the shared models and datasets, so a notebook can fine-tune or serve a model on the GPU node without credentials that reach the rest of the store.

### What comes next

* Retire MinIO once RustFS has run the website for a while: the tenant, its operator and its Longhorn volumes.
* [Part 8]({{< relref "posts/Build a Private Cloud with System on Chips/Part 8 - Analytics and BI with Trino and Superset/index.md" >}}): analytics and BI on the lakehouse with Trino and Superset, Trino and Spark sharing the cluster through Kueue, and lineage in DataHub.
* Build the AI store: the `models` and `datasets` buckets, and per-user keys for the notebooks.
