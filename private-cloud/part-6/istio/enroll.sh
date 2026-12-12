#!/bin/sh
# usage: ./enroll.sh <namespace>   enroll a namespace in the ambient mesh without stale-connection resets:
#   label it, restart its Deployments (their long-lived connections reconnect through ztunnel), restart the public
#   gateway's Envoy pods (fresh upstream pools), then run the health checks three times.
# rollback: kubectl label namespace <ns> istio.io/dataplane-mode-   (then the same two restarts)
set -e
NS=$1; cd "$(dirname "$0")"
kubectl label namespace "$NS" istio.io/dataplane-mode=ambient --overwrite
for d in $(kubectl -n "$NS" get deploy -o name); do kubectl -n "$NS" rollout restart "$d"; done
for d in $(kubectl -n "$NS" get deploy -o name); do kubectl -n "$NS" rollout status "$d" --timeout=600s | tail -1; done
GW=$(kubectl -n envoy-gateway-system get deploy -l gateway.envoyproxy.io/owning-gateway-name=public -o name)
kubectl -n envoy-gateway-system rollout restart "$GW" && kubectl -n envoy-gateway-system rollout status "$GW" --timeout=300s | tail -1
kubectl -n "$NS" get pods -o custom-columns=POD:.metadata.name,READY:.status.containerStatuses[0].ready,MESH:.metadata.annotations.ambient\\.istio\\.io/redirection --no-headers
for i in 1 2 3; do ./check.sh; sleep 15; done
