# Spark Connect for the notebooks (prototype, 2026-12-19; shared server retired 2026-12-20)

> **Retired.** The shared server `spark-connect` was deleted on 2026-12-20: every JupyterHub user now gets a server of
> their own, started and stopped with their notebook server (`blog-animations/jupyterhub/spark_connect_users.py`,
> hub pre-spawn and post-stop hooks, `SPARK_REMOTE` set in the notebook). `spark-connect.yaml` stays as the record of
> the prototype; the ConfigMap `spark-connect` (`connect_server.py`) is still used by every per-user server, so keep it.
> The Service `spark-connect` was deleted too (2026-12-20): with nothing behind it, a stale notebook still pointing at
> `sc://spark-connect.lakehouse.svc:15002` hung instead of failing. (The LocalQueue `spark` it used is the pipelines' own.)
>
> Found while retiring it: with the shared driver (2867Mi), two per-user drivers (2432Mi each) and a scale-up slice of
> driver + 4 executors (11392Mi), the pi-workers flavor's 16Gi memory quota came up about 300Mi short. The slice
> stayed pending for 22 minutes: it can't change flavor (slices keep the original's), and nothing of lower priority
> was running to preempt. Memory, not CPU, is what limits concurrent notebook users on the Pis.

Notebooks get Spark through **Spark Connect**: one server in `lakehouse`, run as an ordinary SparkApplication so Kueue
manages it, at Trino's priority (`interactive`, 1000) in the same ClusterQueue as the batch pipelines (`batch`, 100).
When a notebook needs CPU a pipeline holds, Kueue takes only the pipeline's youngest executors (partial preemption).

```
kubectl -n lakehouse create configmap spark-connect --from-file=connect_server.py
kubectl apply -f spark-connect.yaml
```

From a notebook (pure Python, no Java in the image):

```python
%pip install -q "pyspark-client>=4.1,<4.2"
from pyspark.sql import SparkSession
spark = SparkSession.builder.remote("sc://spark-connect.lakehouse.svc:15002").getOrCreate()
spark.sql("SELECT state, avg(tmax_f) FROM noaa_silver.daily_weather d JOIN noaa_gold.dim_station s USING (station_id) GROUP BY state").show()
```

## How it is built, and why

| Choice | Why |
|---|---|
| A SparkApplication, not the operator's `SparkConnect` resource | Kueue 0.21 integrates `SparkApplication` (and Job, JobSet, Ray, ...) but has no integration for `sparkconnects.sparkoperator.k8s.io`: its pods would bypass quota and priority |
| The Connect **plugin** in a small Python app (`connect_server.py`, `spark.plugins=org.apache.spark.sql.connect.SparkConnectPlugin`) | spark-submit refuses `SparkConnectServer` as a main class in cluster mode on Kubernetes: "Launching Spark Connect server in cluster deploy mode is supported only for YARN" |
| Dynamic Allocation 0 to 4 executors, `executor.instances` unset | Kueue charges the idle server for its driver only (executor PodSet count 0). The CRD rejects `instances: 0` |
| `spark.dynamicAllocation.shuffleTracking.timeout: 120s` | without it, executors holding shuffle data are kept forever: the first test left 6 executors running after the query |
| `maxExecutors: 4` | partial preemption can always free 4 on the Pis' 7 CPU (this driver, a pipeline's driver and its 1-executor floor stay). The first test allowed 6: Dynamic Allocation's last step asked for more than partial preemption can free, and Kueue evicted the whole pipeline instead |

## Measured (2026-12-19)

- Idle: 1 CPU (the driver, on a Pi), no executors. A client connects in about 1 s.
- Alone: a 48-million-row aggregation over silver scaled 0, 1 then 6 executors and took 50 s.
- **With a batch job holding the Pis** (its driver and 5 executors, the server's driver: 7 of 7 CPU): Kueue partially
  preempted the batch job ("Requested scale-down of PodSet executor to 3", then again) down to its floor of 1 executor;
  its driver kept running, the job stayed RUNNING, and Spark decommissioned the executors gracefully
  ("gracefully decommissioned: 2, decommission unfinished: 0"). The notebook's first executor started 113 s after the
  query was sent: a reclaim waits for the executor's decommission (about 30 to 60 s) and Kueue's admission.
- The pipeline's `noaa-pipeline-*` apps now have 6 Pi CPU, not 7, while the server runs (its driver holds 1).

## Open

- First-query latency under contention (~1.5 to 2 min) comes from the reclaim; a warm executor (`minExecutors: 1`, one
  more CPU always held) or letting the notebook's executors start on the GPU node's idle Spark share would cut it.
- One shared server: Spark Connect keeps sessions apart, but users share its executors and its catalog access,
  including writes.
- Recreating the application under the same name must wait until its old pods are gone, or the operator leaves the
  new one in PENDING_RERUN.
