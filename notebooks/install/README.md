# JupyterHub + Kueue install files

The configuration behind notebooks.pradeepr.cloud, from Part 5 of the "Build a Private Cloud with System on Chips"
series on [pradeepr.cloud](https://pradeepr.cloud) ("Stack a Notebook Platform on the Private Cloud with JupyterHub,
Kueue and Single Sign-On").

| File | What it is |
|---|---|
| `kueue-values.yaml` | Helm values for Kueue v0.21.0: only the plain-pod integration, Kueue limited to namespaces labelled `kueue-managed=true`, and KueueViz (its Ingress off: this cluster routes it with Envoy Gateway, behind the GitHub sign-in). Install with `helm upgrade --install kueue oci://registry.k8s.io/kueue/charts/kueue --version 0.21.0 -n kueue-system --create-namespace -f kueue-values.yaml`. |
| `jupyterhub-values.yaml` | The complete Helm values for the JupyterHub chart (4.4.4): sign-in through Dex, the servers' image, storage and sizes, the Kueue hooks (`hub.extraConfig`), the two Python files below (`hub.extraFiles`) and the `kueue-sync` service. Install with `helm repo add jupyterhub https://hub.jupyter.org/helm-chart/`, then `helm upgrade --install jupyterhub jupyterhub/jupyterhub --version 4.4.4 -n jupyterhub -f jupyterhub-values.yaml`. |
| `kueue_queues.py` | Creates each hub user's Kueue ClusterQueue (`jhub-user-<user>`, in cohort `jupyterhub`) and LocalQueue (`user-<user>`, in `jupyter-users`). Called by the hub's pre-spawn and post-auth hooks. |
| `kueue_sync.py` | The `kueue-sync` managed service: every 15 seconds it creates missing queues and removes the queues of deleted users. |

The two Python files are also embedded in `jupyterhub-values.yaml` (`hub.extraFiles`); the copies here are the same code,
easier to read.

**These were written for this blog's homelab setup**, not taken from JupyterHub or Kueue, and tested only there (Kueue
v0.21.0, Kubernetes 1.36, one user). Treat them as an example to adapt:

* Names are this cluster's: the hostname `kueueviz.pradeepr.cloud` in `kueue-values.yaml`, the namespaces `jupyterhub` and `jupyter-users`, the cohort `jupyterhub`, the flavor
  `default-flavor`, the hosts under `pradeepr.cloud`, and the GitHub account on the allow list.
* The hub's ServiceAccount needs RBAC for `clusterqueues` (cluster-wide) and `localqueues` (in `jupyter-users`), and the
  Cohort, ResourceFlavor and namespace must exist first (see the post).
* The client secret for Dex is read from a Kubernetes Secret (`dex-oauth`), not stored here.
* They use Kueue's `v1beta2` API; a future Kueue API version will need an update.
| `spark_connect_users.py` | A Spark Connect server per user, started by the hub's pre-spawn hook and deleted by its post-stop hook (so idle culling stops it too): SparkApplication `spark-connect-<user>-<time>` at priority `interactive`, LocalQueue `spark-<user>` in front of ClusterQueue `lakehouse`, Service `spark-connect-<user>`, and `SPARK_REMOTE` set in the notebook server. Embedded into the values by `embed_files.py`. |
| `70-spark-connect-rbac.yaml` | The Role and RoleBinding that let the hub create those three in namespace `lakehouse`. |
