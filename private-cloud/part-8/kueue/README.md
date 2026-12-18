# Trino and Spark in one Kueue cohort

[`kueue-cohort.yaml`](kueue-cohort.yaml) defines two flavors, `pi-workers` (the arm64 Pis) and `4090` (the
amd64 GPU node), two priorities, `interactive` for Trino and `batch` for Spark, and two ClusterQueues in cohort `lakehouse`:

| ClusterQueue | Priority | Flavors, in order | Borrows |
|---|---|---|---|
| `trino` | interactive 1000 | 4090 4 CPU / 20 GiB | nothing; Trino stays on the GPU node |
| `lakehouse` (Spark) | batch 100 | pi-workers 7 CPU / 16 GiB, then 4090 12 CPU / 32 GiB | Trino's idle 4 CPU |

- **Trino workers** are plain pods to Kueue: the worker pod template carries `kueue.x-k8s.io/queue-name: trino` and
  `kueue.x-k8s.io/priority-class: interactive` (see `../trino/trino-values.yaml`). KEDA sets the replica count, Kueue
  admits each worker against the budget and gates the rest. Don't name a WorkloadPriorityClass `default`.
- **Spark Dynamic Allocation** (`elastic-job` annotation, gate `ElasticJobsViaWorkloadSlicesForSparkApplication`):
  1 to 15 executors. A replacement workload slice keeps the executor pod set's first flavor, so Spark lists the GPU
  node first; executors that start on the Pis can't grow onto it.
- **Partial preemption** (KEP-975, gate `PartialPreemption`): `kueue.x-k8s.io/partial-preemption: "true"` on the
  app, `kueue.x-k8s.io/podset-partial-preemption-min-retained-count: "1"` on the executor template, plus Spark's own
  `spark.decommission.enabled` and `spark.storage.decommission.*`; Kueue doesn't set those. Executor grace 120 s.

Measured on 2026-12-16: backfill 12 min on 15 GPU-node executors vs 32 min on 4 Pi executors; with two reclaims by
Trino in the middle, 14 min, same rows, executors gracefully decommissioned in about 60 s each. Trino with one worker
on a Pi: 5x slower, hence no Pi flavor for Trino. [`test-spark-borrow.yaml`](test-spark-borrow.yaml) is the SparkPi
that shows borrowing.

**Update 2026-12-18.** The GPU-node flavor is now named `4090` (the same node, used for CPU and memory only), and
Spark's queue lists the Pis first: the driver and up to 6 executors (`maxExecutors: 6`) fit the Pis' free memory, and a
full backfill there takes 29 minutes (12 minutes with 15 executors on the 4090 node). A 7th executor fit the quota but
no single Pi had memory left for it; Kueue's quota is cluster-wide and can't see per-node fragmentation. Trino's KEDA
maximum is 8 workers, and Superset's Trino connection asks for all 8 (`required_workers_count`).
