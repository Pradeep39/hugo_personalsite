"""Per-user Kueue queues for JupyterHub (used by the hub's pre-spawn/post-auth hooks and the
kueue-sync service).

Every hub user gets
  * ClusterQueue  jhub-user-<slug>  in cohort "jupyterhub": the user's own guaranteed quota
    (never lent), able to borrow from the cohort's shared spare pool;
  * LocalQueue    user-<slug>       in namespace jupyter-users, pointing at that ClusterQueue.
Notebook server pods carry kueue.x-k8s.io/queue-name=user-<slug>, so Kueue admits them
through the owner's queue.

ensure() only creates missing queues: quota edits made by hand to an existing ClusterQueue
are kept.
"""
import hashlib
import logging
import re

from kubernetes_asyncio import client, config
from kubernetes_asyncio.client.rest import ApiException

log = logging.getLogger("kueue-queues")

GROUP, VERSION = "kueue.x-k8s.io", "v1beta2"
USER_NAMESPACE = "jupyter-users"
COHORT = "jupyterhub"
FLAVOR = "default-flavor"
USER_QUOTA = {"cpu": "1", "memory": "2Gi"}  # each user's own guaranteed share
MANAGED_BY = {"app.kubernetes.io/managed-by": "jupyterhub-kueue-sync"}
USERNAME_ANNOTATION = "hub.jupyter.org/username"

_api_client = None


def slug(username):
    """A DNS-1123-safe, unique form of a JupyterHub username."""
    s = re.sub(r"[^a-z0-9-]+", "-", username.lower()).strip("-")[:40].strip("-")
    if s != username or not s:  # anything changed: add a hash so different names never collide
        s = (s or "user") + "-" + hashlib.sha256(username.encode()).hexdigest()[:8]
    return s


def queue_names(username):
    s = slug(username)
    return {"slug": s, "cluster_queue": f"jhub-user-{s}", "local_queue": f"user-{s}"}


async def _custom_api():
    global _api_client
    if _api_client is None:
        config.load_incluster_config()
        _api_client = client.ApiClient()
    return client.CustomObjectsApi(_api_client)


def _cluster_queue(username, names):
    quota = lambda r: {"name": r, "nominalQuota": USER_QUOTA[r], "lendingLimit": "0"}
    return {
        "apiVersion": f"{GROUP}/{VERSION}",
        "kind": "ClusterQueue",
        "metadata": {
            "name": names["cluster_queue"],
            "labels": dict(MANAGED_BY),
            "annotations": {USERNAME_ANNOTATION: username},
        },
        "spec": {
            "cohortName": COHORT,
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": USER_NAMESPACE}},
            "queueingStrategy": "BestEffortFIFO",
            "resourceGroups": [{
                "coveredResources": ["cpu", "memory"],
                "flavors": [{"name": FLAVOR, "resources": [quota("cpu"), quota("memory")]}],
            }],
            # never evict a running notebook server to make room for someone else
            "preemption": {"reclaimWithinCohort": "Never", "withinClusterQueue": "Never",
                           "borrowWithinCohort": {"policy": "Never"}},
        },
    }


def _local_queue(username, names):
    return {
        "apiVersion": f"{GROUP}/{VERSION}",
        "kind": "LocalQueue",
        "metadata": {
            "name": names["local_queue"],
            "namespace": USER_NAMESPACE,
            "labels": dict(MANAGED_BY),
            "annotations": {USERNAME_ANNOTATION: username},
        },
        "spec": {"clusterQueue": names["cluster_queue"]},
    }


async def ensure(username):
    """Create the user's ClusterQueue and LocalQueue if they don't exist. Returns the names."""
    api = await _custom_api()
    names = queue_names(username)
    for create in (
        lambda: api.create_cluster_custom_object(GROUP, VERSION, "clusterqueues", _cluster_queue(username, names)),
        lambda: api.create_namespaced_custom_object(GROUP, VERSION, USER_NAMESPACE, "localqueues",
                                                    _local_queue(username, names)),
    ):
        try:
            await create()
            log.info("created queue for %s", username)
        except ApiException as e:
            if e.status != 409:  # 409: already exists
                raise
    return names


async def remove(username):
    """Delete the queues of a user who no longer exists in the hub."""
    api = await _custom_api()
    names = queue_names(username)
    for delete in (
        lambda: api.delete_namespaced_custom_object(GROUP, VERSION, USER_NAMESPACE, "localqueues", names["local_queue"]),
        lambda: api.delete_cluster_custom_object(GROUP, VERSION, "clusterqueues", names["cluster_queue"]),
    ):
        try:
            await delete()
        except ApiException as e:
            if e.status != 404:
                raise
    log.info("removed queues of deleted user %s", username)


async def reconcile(usernames):
    """Queues for every current user; queues of users that were deleted are removed."""
    for name in usernames:
        await ensure(name)
    if not usernames:  # never mass-delete on an empty (possibly failed) user listing
        return
    api = await _custom_api()
    selector = ",".join(f"{k}={v}" for k, v in MANAGED_BY.items())
    existing = await api.list_cluster_custom_object(GROUP, VERSION, "clusterqueues", label_selector=selector)
    current = set(usernames)
    for cq in existing.get("items", []):
        owner = cq["metadata"].get("annotations", {}).get(USERNAME_ANNOTATION)
        if owner and owner not in current:
            await remove(owner)
