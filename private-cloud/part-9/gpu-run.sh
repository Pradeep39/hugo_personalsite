#!/bin/bash
# Run one experiment on the RTX 4090: ship this folder's Python as ConfigMap tp-pp-code, start a short-lived pod
# through Kueue (LocalQueue gpu in namespace tp-pp, the whole GPU), with the model cache volume, and stream its output.
#   ./gpu-run.sh nccl_multirank.py 4
#   MPS=0 ./gpu-run.sh run.py --tp 4 --pp 1
# Settings (environment): GPU_RUN_KUBECONFIG (else KUBECONFIG), NS, QUEUE (a Kueue LocalQueue), IMG (any image with
# PyTorch 2.5+ and CUDA), PVC (the model cache from 00-model-cache.yaml), NODE_POOL (the GPU node's label value).
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG=${GPU_RUN_KUBECONFIG:-${KUBECONFIG:-$HOME/.kube/config}}
NS=${NS:-tp-pp}; QUEUE=${QUEUE:-gpu}; PVC=${PVC:-tp-pp-models}; NODE_POOL=${NODE_POOL:-gpu}
IMG=${IMG:-ghcr.io/pradeep39/pytorch-manim:2026-12-08-470c9f4}
NAME=tp-pp-$(date +%H%M%S)
kubectl -n $NS create configmap tp-pp-code --from-file=run.sh $(for f in *.py; do printf -- '--from-file=%s ' "$f"; done) \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
# POD_ENV="K=V K2=V2": extra environment for the pod (e.g. LD_PRELOAD of another libnccl)
ENVJSON=$(python3 -c 'import json,os,sys; e=[{"name":"MPS","value":os.environ.get("MPS","1")},{"name":"PYTHONUNBUFFERED","value":"1"}]; e+=[{"name":k,"value":v} for k,v in (x.split("=",1) for x in os.environ.get("POD_ENV","").split())]; print(json.dumps(e))')
ARGS=$(python3 -c 'import json,sys; print(json.dumps(["sh", "/code/run.sh"] + sys.argv[1:]))' "$@")
kubectl -n $NS run "$NAME" --rm --attach --pod-running-timeout=30m --restart=Never --image=$IMG --labels=kueue.x-k8s.io/queue-name=$QUEUE \
  --overrides="$(cat <<EOF
{"spec": {
  "runtimeClassName": "nvidia",
  "nodeSelector": {"node.pradeepr.cloud/pool": "$NODE_POOL"},
  "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "gpu", "effect": "PreferNoSchedule"}],
  "containers": [{
    "name": "$NAME", "image": "$IMG", "command": $ARGS,
    "env": $ENVJSON,
    "resources": {"requests": {"cpu": "8", "memory": "24Gi", "nvidia.com/gpu": "1"}, "limits": {"nvidia.com/gpu": "1"}},
    "volumeMounts": [{"name": "code", "mountPath": "/code"}, {"name": "models", "mountPath": "/models"},
                     {"name": "shm", "mountPath": "/dev/shm"}]}],
  "volumes": [{"name": "code", "configMap": {"name": "tp-pp-code"}},
              {"name": "models", "persistentVolumeClaim": {"claimName": "$PVC"}},
              {"name": "shm", "emptyDir": {"medium": "Memory", "sizeLimit": "4Gi"}}]}}
EOF
)" 2>&1 | grep -v "^If you don't see a command prompt\|^All commands and output"
