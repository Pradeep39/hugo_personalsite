# Private Cloud, Part 6: post-quantum pod network

Files from [Part 6 - Make the Private Cloud Post-Quantum Ready](https://minio.pradeepr.cloud/mysite/public/posts/build-a-private-cloud-with-system-on-chips/part-6---post-quantum-ready.html):
Flannel's WireGuard backend with [Rosenpass](https://rosenpass.eu/) adding a post-quantum pre-shared key between every
pair of nodes.

| File | What it is |
|---|---|
| `wg-precheck.yaml` | Step 2a: a throwaway DaemonSet that checks every node can create a WireGuard device |
| `rosenpass.yaml` | Step 2d: namespace, RBAC, the `rosenpass-scripts` ConfigMap and the Rosenpass DaemonSet |
| `pq-inventory.sh` | Step 1, reusable: inventories every encrypted path in a cluster and reports which negotiate a post-quantum key exchange. Needs kubectl and jq; `./pq-inventory.sh --check` runs the pre-flight checks, `./pq-inventory.sh --out report.md` the inventory |
| `istio/` | Addendum: Istio ambient mesh, mutual TLS between services with a post-quantum key exchange |

The three scripts live inside `rosenpass.yaml`, in the `rosenpass-scripts` ConfigMap, and are mounted at `/scripts`:

* `run-rosenpass.sh` (container `rosenpass`): generates the node's keypair once, then runs `rosenpass exchange-config`
  and restarts it whenever the configuration or a peer's public key changes.
* `controller.py` (container `controller`): publishes this node's public key as ConfigMap `rosenpass-pk-<node>` and
  writes the Rosenpass configuration from the other nodes' keys and Flannel's node annotations. Only the node whose
  name sorts first in each pair starts the exchange, and the API is polled for metadata only.
* `apply-psk.sh` (container `psk`): copies each new key into `flannel-wg` as that peer's pre-shared key
  (`wg set flannel-wg peer <key> preshared-key <file>`). It never creates peers.

Steps 2b and 2c (switching Flannel to `"Backend": {"Type": "wireguard"}` and removing `flannel.1`) are plain `kubectl`
commands, shown in the post.

Know before you deploy: Rosenpass fails closed. If two nodes stop completing exchanges, after three minutes their key
is replaced with random bytes and pod traffic between them stops until the exchange resumes.
