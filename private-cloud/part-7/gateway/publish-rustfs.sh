#!/bin/sh
# Step 4: publish RustFS through Envoy Gateway. Safe to run again: the listeners, the oauth2-proxy grant entry and the
# sign-in return-URL target are only added when missing. DRY_RUN=1 validates everything on the server, changes nothing.
#   usage: [DRY_RUN=1] ./publish-rustfs.sh
set -eu
cd "$(dirname "$0")"
DRY=""; [ "${DRY_RUN:-0}" = 1 ] && DRY="--dry-run=server"

# 1) certificates first: the listeners reference their Secrets
kubectl apply $DRY -f rustfs-certificates.yaml
[ -z "$DRY" ] && kubectl -n rustfs wait --for=condition=Ready certificate/rustfs-endpoint certificate/rustfs-console --timeout=300s

# 2) one HTTPS listener per hostname on gateway/public, added only if missing
for name in https-rustfs https-rustfs-console; do
  if kubectl -n gateway get gateway public -o jsonpath='{.spec.listeners[*].name}' | tr ' ' '\n' | grep -qx "$name"; then
    echo "gateway/public: listener $name already present"
  else
    python3 - "$name" > /tmp/listener-patch.json <<'PY'
import sys, json, yaml
l = next(x for x in yaml.safe_load(open("gateway-listeners.yaml")) if x["name"] == sys.argv[1])
print(json.dumps([{"op": "add", "path": "/spec/listeners/-", "value": l}]))
PY
    kubectl -n gateway patch gateway public --type json $DRY --patch-file /tmp/listener-patch.json
  fi
done

# 3) the two existing objects that need one entry each
if ! kubectl -n auth get referencegrant allow-securitypolicies-oauth2-proxy -o jsonpath='{.spec.from[*].namespace}' | tr ' ' '\n' | grep -qx rustfs; then
  kubectl -n auth patch referencegrant allow-securitypolicies-oauth2-proxy --type json $DRY \
    -p '[{"op":"add","path":"/spec/from/-","value":{"group":"gateway.envoyproxy.io","kind":"SecurityPolicy","namespace":"rustfs"}}]'
fi
if ! kubectl -n gateway get clienttrafficpolicy signin-return-url -o jsonpath='{.spec.targetRefs[*].sectionName}' | tr ' ' '\n' | grep -qx https-rustfs-console; then
  kubectl -n gateway patch clienttrafficpolicy signin-return-url --type json $DRY \
    -p '[{"op":"add","path":"/spec/targetRefs/-","value":{"group":"gateway.networking.k8s.io","kind":"Gateway","name":"public","sectionName":"https-rustfs-console"}}]'
fi

# 4) the routes and the sign-in policy
kubectl apply $DRY -f rustfs-routes.yaml
[ -n "$DRY" ] && { echo "dry run: nothing changed"; exit 0; }
kubectl -n gateway get gateway public -o jsonpath='{range .status.listeners[?(@.name=="https-rustfs")]}{.name}: {.attachedRoutes} route(s){"\n"}{end}{range .status.listeners[?(@.name=="https-rustfs-console")]}{.name}: {.attachedRoutes} route(s){"\n"}{end}'
