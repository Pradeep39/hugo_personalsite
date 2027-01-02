#!/bin/bash
# Provision a gRPC endpoint for a model on the GPU node: TP x PP ranks, each on --gpu-fraction of the GPU.
#
#   ./endpoint.sh up <name> --model <hf-id-or-path> [--tp N] [--pp N] [--gpu-fraction 0.25] [-- <vLLM engine args>]
#   ./endpoint.sh status <name>            the Deployment, its pod, and Kueue's workload
#   ./endpoint.sh logs <name>              the server's log
#   ./endpoint.sh test <name> [prompt]     health, model info and one streamed answer, from a pod in the cluster
#   ./endpoint.sh down <name>              delete the endpoint (the cache volume and its models stay)
#
# The endpoint is a Deployment with one pod (the whole GPU, admitted by Kueue) and a Service <name>.<NS>:50051 that
# speaks vLLM's gRPC API (vllm.grpc.engine.VllmEngine, with gRPC health checking and reflection). Inside the pod, a
# one-node Ray cluster divides the GPU: a placement group of TP x PP bundles of --gpu-fraction each, one vLLM rank
# per bundle, each an MPS client with that share of the SMs, NCCL with several ranks per GPU between them.
# Settings (environment): NS (llm), QUEUE (gpu), PVC (llm-cache), NODE_POOL (gpu), IMG (vllm/vllm-openai:v0.36.0),
# CPU (8), MEMORY (24Gi); HF_TOKEN_SECRET (llm-hf-token: an optional Secret with key "token", for gated models).
set -euo pipefail
cd "$(dirname "$0")"
NS=${NS:-llm}; QUEUE=${QUEUE:-gpu}; PVC=${PVC:-llm-cache}; NODE_POOL=${NODE_POOL:-gpu}
IMG=${IMG:-vllm/vllm-openai:v0.36.0}; CPU=${CPU:-8}; MEMORY=${MEMORY:-24Gi}
HF_TOKEN_SECRET=${HF_TOKEN_SECRET:-llm-hf-token}

usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
[ $# -ge 2 ] || usage
cmd=$1 name=$2; shift 2
[[ $name =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]] || { echo "name: lower-case letters, digits and '-'"; exit 1; }

case $cmd in
up)
  model="" tp=1 pp=1 frac=0.25 extra=()
  while [ $# -gt 0 ]; do
    case $1 in
      --model) model=$2; shift 2 ;;
      --tp) tp=$2; shift 2 ;;
      --pp) pp=$2; shift 2 ;;
      --gpu-fraction) frac=$2; shift 2 ;;
      --) shift; extra=("$@"); break ;;
      *) extra+=("$1"); shift ;;
    esac
  done
  [ -n "$model" ] || { echo "--model is required"; exit 1; }
  python3 -c "import sys; w=$tp*$pp; f=$frac; sys.exit(0 if w*f <= 1+1e-9 else f'{w} ranks x {f} GPU = {w*f:g} GPUs: more than the one GPU')"
  kubectl -n "$NS" create configmap llm-endpoint-code --from-file=serve.py --from-file=entrypoint.sh \
    --from-file=client.py --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  NAME=$name MODEL=$model TP=$tp PP=$pp FRAC=$frac NS=$NS QUEUE=$QUEUE PVC=$PVC NODE_POOL=$NODE_POOL IMG=$IMG \
  CPU=$CPU MEMORY=$MEMORY SECRET=$HF_TOKEN_SECRET python3 - ${extra[@]+"${extra[@]}"} <<'PY' | kubectl apply -f -
import json, os, sys
e = os.environ
args = ["sh", "/app/entrypoint.sh", "--model", e["MODEL"], "--tp", e["TP"], "--pp", e["PP"],
        "--gpu-fraction", e["FRAC"], "--port", "50051"] + sys.argv[1:]
labels = {"app.kubernetes.io/name": "llm-endpoint", "llm-endpoint": e["NAME"]}
probe = lambda **k: {"grpc": {"port": 50051}, "periodSeconds": 10, **k}
deploy = {
  "apiVersion": "apps/v1", "kind": "Deployment",
  "metadata": {"name": e["NAME"], "namespace": e["NS"], "labels": labels,
               "annotations": {"llm-endpoint/model": e["MODEL"], "llm-endpoint/layout":
                               f"tp={e['TP']} pp={e['PP']} gpu-fraction={e['FRAC']}"}},
  "spec": {
    "replicas": 1, "strategy": {"type": "Recreate"},          # one GPU: the old pod must go before the new one
    "progressDeadlineSeconds": 3600,                          # a first download of a large model takes a while
    "selector": {"matchLabels": labels},
    "template": {
      "metadata": {"labels": {**labels, "kueue.x-k8s.io/queue-name": e["QUEUE"]},
                   "annotations": {"llm-endpoint/model": e["MODEL"]}},
      "spec": {
        "runtimeClassName": "nvidia",
        "nodeSelector": {"node.pradeepr.cloud/pool": e["NODE_POOL"]},
        "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "gpu", "effect": "PreferNoSchedule"}],
        "terminationGracePeriodSeconds": 60,
        "containers": [{
          "name": "vllm", "image": e["IMG"], "command": args,
          "ports": [{"name": "grpc", "containerPort": 50051}],
          "env": [{"name": "HF_TOKEN", "valueFrom": {"secretKeyRef": {"name": e["SECRET"], "key": "token",
                                                                       "optional": True}}}],
          "resources": {"requests": {"cpu": e["CPU"], "memory": e["MEMORY"], "nvidia.com/gpu": "1"},
                        "limits": {"nvidia.com/gpu": "1"}},
          # gRPC health checking, served by vLLM: SERVING once the model is loaded (a first download can take long)
          "startupProbe": probe(failureThreshold=360),
          "readinessProbe": probe(),
          "livenessProbe": probe(periodSeconds=30, failureThreshold=4, timeoutSeconds=10),
          "volumeMounts": [{"name": "code", "mountPath": "/app"}, {"name": "cache", "mountPath": "/models"},
                           {"name": "shm", "mountPath": "/dev/shm"}]}],
        "volumes": [{"name": "code", "configMap": {"name": "llm-endpoint-code"}},
                    {"name": "cache", "persistentVolumeClaim": {"claimName": e["PVC"]}},
                    {"name": "shm", "emptyDir": {"medium": "Memory", "sizeLimit": "8Gi"}}]}}}}
svc = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": e["NAME"], "namespace": e["NS"], "labels": labels},
       "spec": {"selector": labels, "ports": [{"name": "grpc", "port": 50051, "targetPort": "grpc",
                                                "appProtocol": "kubernetes.io/h2c"}]}}
print(json.dumps({"apiVersion": "v1", "kind": "List", "items": [deploy, svc]}))
PY
  echo "waiting for $name to load its model and report SERVING (a first download can take a while)..."
  for i in $(seq 360); do                  # up to an hour, like the startup probe; stop at the first crash
    sleep 10
    st=$(kubectl -n "$NS" get pods -l llm-endpoint="$name" -o jsonpath='{range .items[*]}{.status.containerStatuses[0].ready} {.status.containerStatuses[0].restartCount} {.status.containerStatuses[0].state.waiting.reason}{"\n"}{end}' 2>/dev/null | tail -1)
    set -- $st
    [ "${1:-}" = true ] && { echo "endpoint ready: $name.$NS.svc.cluster.local:50051 (inside the cluster)"; exit 0; }
    if [ "${2:-0}" -gt 0 ]; then
      echo "the server crashed (${3:-restarting}); its last lines:"
      kubectl -n "$NS" logs deploy/"$name" --previous --tail=400 2>/dev/null | grep -v "Warning" \
        | grep -E "[A-Za-z]+(Error|Exception): " | tail -4
      exit 1
    fi
  done
  echo "not ready after an hour: ./endpoint.sh logs $name"; exit 1
  ;;
status)
  kubectl -n "$NS" get deploy,svc -l llm-endpoint="$name" -o wide
  kubectl -n "$NS" get pods -l llm-endpoint="$name" -o wide
  kubectl -n "$NS" get workloads 2>/dev/null | grep -E "NAME|$name" || true
  ;;
logs)
  kubectl -n "$NS" logs deploy/"$name" --tail=${TAIL:-100}
  ;;
test)
  model=$(kubectl -n "$NS" get deploy "$name" -o jsonpath='{.metadata.annotations.llm-endpoint/model}')
  prompt=${*:-What is the capital of New Jersey? Answer in one sentence.}
  kubectl -n "$NS" delete pod "$name-test" --ignore-not-found >/dev/null
  kubectl -n "$NS" run "$name-test" --rm --attach --pod-running-timeout=10m --restart=Never --image="$IMG" \
    --overrides="$(NAME=$name NS=$NS MODEL=$model PROMPT=$prompt PVC=$PVC NODE_POOL=$NODE_POOL IMG=$IMG python3 -c '
import json, os; e = os.environ
print(json.dumps({"spec": {
  "nodeSelector": {"node.pradeepr.cloud/pool": e["NODE_POOL"]},
  "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "gpu", "effect": "PreferNoSchedule"}],
  "containers": [{"name": e["NAME"] + "-test", "image": e["IMG"],
    "command": ["python3", "/app/client.py", "--target", e["NAME"] + "." + e["NS"] + ":50051", "--model", e["MODEL"],
                e["PROMPT"]],
    "env": [{"name": "PYTHONPATH", "value": "/models/pylib-serve"}, {"name": "HF_HOME", "value": "/models/hf"}],
    "volumeMounts": [{"name": "code", "mountPath": "/app"}, {"name": "cache", "mountPath": "/models"}]}],
  "volumes": [{"name": "code", "configMap": {"name": "llm-endpoint-code"}},
              {"name": "cache", "persistentVolumeClaim": {"claimName": e["PVC"]}}]}}))')" \
    2>&1 | grep -v "Warning\|warn(\|^If you don.t see\|^All commands"
  ;;
down)
  kubectl -n "$NS" delete deploy,svc -l llm-endpoint="$name"
  ;;
*) usage ;;
esac
