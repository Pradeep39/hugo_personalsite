# Trino and Spark in one Kueue cohort

[`kueue-cohort.yaml`](kueue-cohort.yaml) defines two flavors, `pi-workers` (the arm64 Pis) and `hpomen45l` (the
amd64 GPU node), two priorities, `interactive` for Trino and `batch` for Spark, and two ClusterQueues in cohort `lakehouse`:

| ClusterQueue | Priority | Flavors, in order | Borrows |
|---|---|---|---|
| `trino` | interactive 1000 | hpomen45l 4 CPU / 20 GiB | nothing; Trino stays on the GPU node |
| `lakehouse` (Spark) | batch 100 | hpomen45l 12 CPU / 32 GiB, then pi-workers 5 CPU / 12 GiB | Trino's idle 4 CPU |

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
