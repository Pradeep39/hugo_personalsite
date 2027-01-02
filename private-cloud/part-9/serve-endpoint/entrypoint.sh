#!/bin/sh
# The endpoint container's entry point: MPS, a one-node Ray cluster, then serve_llm.py with its arguments.
#   entrypoint.sh --model <id or path> --tp 2 --pp 2 [--gpu-fraction 0.25] [--name <served name>] [...]
set -eu
export HF_HOME=${HF_HOME:-/models/hf}
# MPS: the ranks' kernels run on the GPU side by side, each limited to its share of the SMs
export CUDA_MPS_PIPE_DIRECTORY=/tmp/mps-pipe CUDA_MPS_LOG_DIRECTORY=/tmp/mps-log
mkdir -p $CUDA_MPS_PIPE_DIRECTORY $CUDA_MPS_LOG_DIRECTORY
nvidia-cuda-mps-control -d && echo "MPS daemon started"
# Ray: this pod's GPU as one Ray GPU, which the placement group divides between the ranks
# (Ray 2.61 requires a cluster token: every process in this pod reads the same one from ~/.ray)
export RAY_ADDRESS=127.0.0.1:6379
ray get-auth-token --generate >/dev/null 2>&1 || true
ray start --head --port=6379 --num-gpus=1 --disable-usage-stats --include-dashboard=false >/tmp/ray-start.log 2>&1 \
  || { cat /tmp/ray-start.log; exit 1; }
echo "Ray head started"
exec python "$(dirname "$0")/serve_llm.py" "$@"
