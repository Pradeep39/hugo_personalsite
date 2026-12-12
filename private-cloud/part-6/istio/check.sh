#!/bin/sh
# usage: ./check.sh  -> runs checks.py once from a pod outside the mesh (kube-flannel namespace)
cd "$(dirname "$0")"
kubectl create configmap mesh-checks -n kube-flannel --from-file=checks.py --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl run mesh-check-$$ -n kube-flannel --rm -i --restart=Never --image=python:3.14-slim-trixie \
  --overrides='{"spec":{"containers":[{"name":"c","image":"python:3.14-slim-trixie","command":["python3","/c/checks.py"],"volumeMounts":[{"name":"c","mountPath":"/c"}]}],"volumes":[{"name":"c","configMap":{"name":"mesh-checks"}}]}}' 2>&1 \
  | grep -v -E "pod .* deleted|container logs|command prompt"
