"""A Spark Connect server per JupyterHub user, alive while the user's notebook server runs (hub pre-spawn and
post-stop hooks).

For user <slug>, in namespace lakehouse:
  * LocalQueue         spark-<slug>            -> ClusterQueue lakehouse (with the batch pipelines)
  * SparkApplication   spark-connect-<slug>-<t> the server: the Spark Connect plugin (connect_server.py, ConfigMap
                                                spark-connect) at priority "interactive", Dynamic Allocation 0 to 4
  * Service            spark-connect-<slug>    sc://spark-connect-<slug>.lakehouse.svc:15002, set as SPARK_REMOTE in
                                                the user's notebook server, so SparkSession.builder.getOrCreate() connects
The server runs ghcr.io/pradeep39/spark-python (github.com/Pradeep39/jupyter-images): Spark 4.1.4 with Python 3.11 and 3.14,
the notebook images' Pythons. Spark Connect runs a notebook's Python UDFs on the executors' Python, which must share the
notebook's minor version, so each server sets spark.pyspark.python to the one its user's notebook runs.
The application gets a fresh name at every start (a SparkApplication recreated under the same name too soon after a
delete stays in PENDING_RERUN); the Service finds it by label. stop() deletes the user's applications; the queue and
the Service stay (they hold nothing).
"""
import copy
import logging
import time

from kubernetes_asyncio import client, config
from kubernetes_asyncio.client.rest import ApiException

import kueue_queues

log = logging.getLogger("spark-connect-users")

NAMESPACE = "lakehouse"
CLUSTER_QUEUE = "lakehouse"
PORT = 15002
APP_LABEL = "hub.jupyter.org/spark-connect"       # the user's slug, on the application and its driver pod
MANAGED_BY = {"app.kubernetes.io/managed-by": "jupyterhub-spark-connect"}

SPARK_CONF = {
    "spark.plugins": "org.apache.spark.sql.connect.SparkConnectPlugin",
    "spark.connect.grpc.binding.port": str(PORT),
    # Spark adds 40% to a Python app's driver by default; here the Python part is only a launcher, the work is the JVM's
    "spark.driver.memoryOverheadFactor": "0.1",
    "spark.jars.packages": ",".join([
        "org.apache.iceberg:iceberg-spark-runtime-4.1_2.13:1.12.0", "org.apache.iceberg:iceberg-aws-bundle:1.12.0",
        "org.apache.hadoop:hadoop-aws:3.4.2", "software.amazon.awssdk:s3-transfer-manager:2.54.17",
        "software.amazon.awssdk:apache-client:2.54.17"]),
    "spark.jars.excludes": "software.amazon.awssdk:bundle",
    "spark.jars.ivy": "/tmp/ivy",
    "spark.sql.extensions": "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
    "spark.sql.catalog.lake": "org.apache.iceberg.spark.SparkCatalog",
    "spark.sql.catalog.lake.type": "rest",
    "spark.sql.catalog.lake.uri": "http://rustfs-svc.rustfs.svc:9000/iceberg",
    "spark.sql.catalog.lake.warehouse": "lakehouse",
    "spark.sql.catalog.lake.prefix": "lakehouse",
    "spark.sql.catalog.lake.rest.sigv4-enabled": "true",
    "spark.sql.catalog.lake.rest.signing-name": "s3",
    "spark.sql.catalog.lake.rest.signing-region": "us-east-1",
    "spark.sql.catalog.lake.io-impl": "org.apache.iceberg.aws.s3.S3FileIO",
    "spark.sql.catalog.lake.s3.endpoint": "http://rustfs-svc.rustfs.svc:9000",
    "spark.sql.catalog.lake.s3.path-style-access": "true",
    "spark.sql.defaultCatalog": "lake",
    "spark.hadoop.fs.s3a.endpoint": "http://rustfs-svc.rustfs.svc:9000",
    "spark.hadoop.fs.s3a.endpoint.region": "us-east-1",
    "spark.hadoop.fs.s3a.path.style.access": "true",
    "spark.hadoop.fs.s3a.connection.ssl.enabled": "false",
    "spark.hadoop.fs.s3a.aws.credentials.provider":
        "software.amazon.awssdk.auth.credentials.EnvironmentVariableCredentialsProvider",
    "spark.sql.shuffle.partitions": "24",
    "spark.scheduler.mode": "FAIR",                    # one user's notebook can still run several queries at once
    # spark.driver.maxResultSize: a quarter of the driver (set per server below), so a collect() too big fails, not the driver
    "spark.dynamicAllocation.shuffleTracking.enabled": "true",
    "spark.dynamicAllocation.shuffleTracking.timeout": "120s",
    "spark.dynamicAllocation.executorIdleTimeout": "60s",
    "spark.dynamicAllocation.cachedExecutorIdleTimeout": "30min",   # a forgotten cache() lets go after 30 idle minutes
    "spark.dynamicAllocation.schedulerBacklogTimeout": "2s",
    "spark.decommission.enabled": "true",
    "spark.storage.decommission.enabled": "true",
    "spark.storage.decommission.shuffleBlocks.enabled": "true",
    "spark.storage.decommission.rddBlocks.enabled": "true",
}
# The driver sizes a user can pick (JupyterHub's profile option "spark_driver"). A Pi worker has 8 GB in all and only
# a few free, so everything above 2 GB carries an amd64 node selector: it rules out Kueue's pi-workers flavor (Kueue
# checks quota, not whether a node can fit the pod) and those drivers land on the GPU node. A 4 GB driver on the Pis
# asked for 5.6 GiB with Spark's default overhead for Python apps and found no Pi with room (2026-12-20).
AMD64 = {"kubernetes.io/arch": "amd64"}
DRIVER_SIZES = {"2g": {}, "4g": AMD64, "8g": AMD64, "16g": AMD64}
DEFAULT_DRIVER = "2g"
# Spark 4.1.4 + Python 3.11 and 3.14 (with numpy, pandas, pyarrow); pin a tag the workflow pushed, never latest
SPARK_IMAGE = "ghcr.io/pradeep39/spark-python:2026-12-21-49d7b07"
# the notebook images' Pythons: manimcommunity/manim (the Pi profiles) 3.11, pytorch-manim (the GPU profile) 3.14
PYTHONS = {"3.11": "/opt/py3.11/bin/python", "3.14": "/opt/py3.14/bin/python"}
DEFAULT_PYTHON = "3.11"
S3_ENV = {"envFrom": [{"secretRef": {"name": "lakehouse-s3"}}], "env": [{"name": "AWS_REGION", "value": "us-east-1"}]}

_api = None


async def _apis():
    global _api
    if _api is None:
        config.load_incluster_config()
        _api = client.ApiClient()
    return client.CustomObjectsApi(_api), client.CoreV1Api(_api)


def names(username):
    s = kueue_queues.slug(username)
    return {"slug": s, "queue": f"spark-{s}", "service": f"spark-connect-{s}",
            "remote": f"sc://spark-connect-{s}.{NAMESPACE}.svc:{PORT}"}


def _application(username, n, driver_memory, python=DEFAULT_PYTHON):
    selector = DRIVER_SIZES[driver_memory]
    labels = {**MANAGED_BY, APP_LABEL: n["slug"], "kueue.x-k8s.io/queue-name": n["queue"],
              "kueue.x-k8s.io/priority-class": "interactive"}
    return {
        "apiVersion": "sparkoperator.k8s.io/v1beta2", "kind": "SparkApplication",
        "metadata": {"name": f"spark-connect-{n['slug']}-{int(time.time())}", "namespace": NAMESPACE, "labels": labels,
                     "annotations": {"kueue.x-k8s.io/elastic-job": "true", "kueue.x-k8s.io/partial-preemption": "true",
                                     kueue_queues.USERNAME_ANNOTATION: username}},
        "spec": {
            "type": "Python", "mode": "cluster", "pythonVersion": "3", "sparkVersion": "4.1.4",
            "image": SPARK_IMAGE, "imagePullPolicy": "IfNotPresent",
            "mainApplicationFile": "local:///opt/connect/connect_server.py",
            "restartPolicy": {"type": "OnFailure", "onFailureRetries": 3, "onFailureRetryInterval": 30,
                              "onSubmissionFailureRetries": 3, "onSubmissionFailureRetryInterval": 30},
            "sparkConf": {**SPARK_CONF, "spark.driver.maxResultSize": f"{int(driver_memory[:-1]) * 256}m",  # a quarter
                          "spark.pyspark.python": PYTHONS[python]},          # the executors' Python = the notebook's
            "volumes": [{"name": "connect", "configMap": {"name": "spark-connect"}}],
            "driver": {"cores": 1, "coreRequest": "500m", "memory": driver_memory, "serviceAccount": "spark-operator-spark",
                       "labels": {APP_LABEL: n["slug"]}, "volumeMounts": [{"name": "connect", "mountPath": "/opt/connect"}],
                       **({"nodeSelector": dict(selector),
                           "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "gpu", "effect": "PreferNoSchedule"}]}
                          if selector else {}),
                       **copy.deepcopy(S3_ENV)},
            "executor": {"cores": 1, "memory": "1600m", "terminationGracePeriodSeconds": 120, **copy.deepcopy(S3_ENV)},
            "dynamicAllocation": {"enabled": True, "initialExecutors": 0, "minExecutors": 0, "maxExecutors": 4},
        },
    }


async def _ensure_queue_and_service(custom, core, username, n):
    lq = {"apiVersion": "kueue.x-k8s.io/v1beta2", "kind": "LocalQueue",
          "metadata": {"name": n["queue"], "namespace": NAMESPACE, "labels": dict(MANAGED_BY),
                       "annotations": {kueue_queues.USERNAME_ANNOTATION: username}},
          "spec": {"clusterQueue": CLUSTER_QUEUE}}
    try:
        await custom.create_namespaced_custom_object("kueue.x-k8s.io", "v1beta2", NAMESPACE, "localqueues", lq)
    except ApiException as e:
        if e.status != 409:
            raise
    svc = client.V1Service(
        metadata=client.V1ObjectMeta(name=n["service"], namespace=NAMESPACE, labels=dict(MANAGED_BY),
                                     annotations={kueue_queues.USERNAME_ANNOTATION: username}),
        spec=client.V1ServiceSpec(selector={APP_LABEL: n["slug"], "spark-role": "driver"},
                                  ports=[client.V1ServicePort(name="grpc", port=PORT, target_port=PORT)]))
    try:
        await core.create_namespaced_service(NAMESPACE, svc)
    except ApiException as e:
        if e.status != 409:
            raise


async def _apps(custom, n):
    r = await custom.list_namespaced_custom_object("sparkoperator.k8s.io", "v1beta2", NAMESPACE, "sparkapplications",
                                                   label_selector=f"{APP_LABEL}={n['slug']}")
    return r.get("items", [])


async def ensure(username, driver_memory=DEFAULT_DRIVER, python=DEFAULT_PYTHON):
    """The user's queue, Service and a running (or starting) server with a driver of driver_memory and executors on
    the given Python (the user's notebook's); a running server of another size or Python is replaced (neither can
    change while it runs). Returns the names (with SPARK_REMOTE)."""
    if driver_memory not in DRIVER_SIZES:
        driver_memory = DEFAULT_DRIVER
    if python not in PYTHONS:
        python = DEFAULT_PYTHON
    custom, core = await _apis()
    n = names(username)
    await _ensure_queue_and_service(custom, core, username, n)
    live = [a for a in await _apps(custom, n)
            if (a.get("status", {}).get("applicationState", {}).get("state") or "NEW")
            not in ("COMPLETED", "FAILED", "SUBMISSION_FAILED", "FAILING")]
    want = (driver_memory, SPARK_IMAGE, PYTHONS[python])
    if live and all((a["spec"]["driver"].get("memory"), a["spec"].get("image"),
                     a["spec"].get("sparkConf", {}).get("spark.pyspark.python")) == want for a in live):
        return n
    for a in live:   # another size, image or Python: replace it (the new one gets a fresh name)
        await custom.delete_namespaced_custom_object("sparkoperator.k8s.io", "v1beta2", NAMESPACE, "sparkapplications",
                                                     a["metadata"]["name"])
        log.info("Spark Connect for %s: replaced %s (driver %s)", username, a["metadata"]["name"], a["spec"]["driver"].get("memory"))
    app = _application(username, n, driver_memory, python)
    await custom.create_namespaced_custom_object("sparkoperator.k8s.io", "v1beta2", NAMESPACE, "sparkapplications", app)
    log.info("Spark Connect for %s: created %s (driver %s, Python %s)", username, app["metadata"]["name"], driver_memory, python)
    return n


async def stop(username):
    """Delete the user's servers (their executors go with them)."""
    custom, _ = await _apis()
    n = names(username)
    for a in await _apps(custom, n):
        try:
            await custom.delete_namespaced_custom_object("sparkoperator.k8s.io", "v1beta2", NAMESPACE,
                                                         "sparkapplications", a["metadata"]["name"])
            log.info("Spark Connect for %s: deleted %s", username, a["metadata"]["name"])
        except ApiException as e:
            if e.status != 404:
                raise
