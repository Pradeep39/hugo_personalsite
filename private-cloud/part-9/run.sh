#!/bin/sh
# Start the MPS control daemon in this pod, run one Python entry point, stop the daemon.
# MPS lets the ranks' kernels run on the GPU at the same time (each limited by CUDA_MPS_ACTIVE_THREAD_PERCENTAGE)
# instead of time-slicing whole contexts. MPS=0 runs without it, for comparison.
set -eu
export CUDA_MPS_PIPE_DIRECTORY=/tmp/mps-pipe CUDA_MPS_LOG_DIRECTORY=/tmp/mps-log
cd "$(dirname "$0")"
export PYTHONPATH=${PYLIB:-/models/pylib}:$(pwd)${PYTHONPATH:+:$PYTHONPATH}   # PYLIB: where tokenizers/safetensors are
# NCCL with several ranks on one GPU: 2.30 or later (PyTorch 2.11 ships 2.28, so a newer libnccl is preloaded in its
# place) and NCCL_MULTI_RANK_GPU_ENABLE=1. NCCL_LIB: that library (pip install "nvidia-nccl-cu12>=2.30").
NCCL_LIB=${NCCL_LIB:-/models/nccl/nvidia/nccl/lib/libnccl.so.2}
if [ -f "$NCCL_LIB" ]; then export LD_PRELOAD=$NCCL_LIB${LD_PRELOAD:+:$LD_PRELOAD}; else echo "no $NCCL_LIB: using the bundled NCCL"; fi
export NCCL_MULTI_RANK_GPU_ENABLE=${NCCL_MULTI_RANK_GPU_ENABLE:-1}
if [ "${MPS:-1}" = 1 ]; then
  mkdir -p $CUDA_MPS_PIPE_DIRECTORY $CUDA_MPS_LOG_DIRECTORY
  nvidia-cuda-mps-control -d && echo "MPS daemon started"
  trap 'echo quit | nvidia-cuda-mps-control; echo "MPS daemon stopped"' EXIT
fi
${PYTHON:-python} "$@"
