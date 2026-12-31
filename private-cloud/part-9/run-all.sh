#!/bin/bash
# Run every layout in both modes (each prompt its own micro-batch, and the four prompts as one batch), keep each run's
# output in results/, then print the table: ./run-all.sh   (LAYOUTS="4x1 2x2" ./run-all.sh for some of them)
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p results
for l in ${LAYOUTS:-1x1 4x1 1x4 2x2 4x4}; do
  tp=${l%x*}; pp=${l#*x}
  for mode in micro batched; do
    flag=""; [ $mode = batched ] && flag=--batched
    log=results/${l}-${mode}.log
    echo "== tp=$tp pp=$pp $mode"
    env=""                       # 16 ranks on one GPU: cap NCCL's channels and buffers, or they run the GPU out of memory
    [ $((tp * pp)) -gt 4 ] && env="NCCL_MAX_CTAS=1 NCCL_BUFFSIZE=1048576"
    POD_ENV="$env ${POD_ENV:-}" ./gpu-run.sh run.py --tp $tp --pp $pp $flag > "$log" 2>&1
    grep "RESULT start-up\|Traceback\|Error" "$log" | head -3
  done
done
python3 summarize.py results
