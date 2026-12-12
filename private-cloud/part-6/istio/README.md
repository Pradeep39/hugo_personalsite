# Private Cloud, Part 6 addendum: Istio ambient mesh with post-quantum mTLS

Istio **1.32.1** in ambient mode: one ztunnel per node gives every enrolled service mutual TLS and a SPIFFE identity,
with no sidecars and no application changes. Charts are the `manifests/charts/` folder of the Istio release tarball.

| File | What it is |
|---|---|
| `istiod-values.yaml`, `cni-values.yaml` | `profile: ambient` for istiod and the istio-cni node agent |
| `ztunnel-values.yaml` | `COMPLIANCE_POLICY: pqc`: on 1.32.1 ztunnel otherwise picks classic X25519 between nodes |
| `enroll.sh` | enroll one namespace: label it, restart its Deployments and the gateway's Envoy pods, run the checks |
| `check.sh`, `checks.py` | health checks of the public hostnames and in-cluster Services, from a pod outside the mesh |

```
helm install istio-base   base                          -n istio-system --create-namespace --wait
helm install istiod       istio-control/istio-discovery -n istio-system -f istiod-values.yaml --wait
helm install istio-cni    istio-cni                     -n istio-system -f cni-values.yaml --wait
helm install ztunnel      ztunnel                       -n istio-system -f ztunnel-values.yaml --wait
./enroll.sh nbviewer      # then auth, jupyterhub, kueue-system, myminio, envoy-gateway-system
```

Why `enroll.sh` restarts things: enrolling a namespace resets connections that were opened before it, so a client with
pooled keep-alive connections (Envoy, Dex's connection to the API server) fails once per stale connection. Restarting
the Deployments and the gateway gives everyone fresh connections through the mesh. StatefulSets are left alone.
