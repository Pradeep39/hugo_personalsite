# Tensor and pipeline parallelism on one GPU

Split one GPU into several, one process per slice, and run a real model across them with **tensor parallelism**,
**pipeline parallelism**, or both: Qwen3-14B (INT4 AWQ) on a single RTX 4090, up to 16 processes, each holding
10 attention heads of 10 layers. Each slice is an **MPS** client with its share of the GPU's SMs, and stands in for
one GPU of a multi-GPU cluster.

The ranks talk through **NCCL**, with several ranks on one GPU. NCCL 2.30 and later allow it with an experimental
switch, `NCCL_MULTI_RANK_GPU_ENABLE=1` (the defaults are tuned for about two ranks per GPU). PyTorch 2.11 ships
NCCL 2.28, which refuses (`Duplicate GPU detected : rank 0 and rank 1 both on CUDA device 1000`), so `run.sh`
preloads a newer `libnccl.so.2` in its place.

It is an experiment for learning, not a way to run a model faster: on one GPU, splitting adds communication and no
memory bandwidth. It shows the mechanics: where the parallelisms communicate, how often, what it costs, and what a
pipeline bubble looks like. Written for part 9 of [Build a Private Cloud with System on Chips](https://pradeepr.cloud).

## What's here

| File | What it is |
|---|---|
| `ncclcomm.py` | The communication: one NCCL communicator per group of the layout (each stage's tensor-parallel ranks, each pipeline hand-off, the hand-back from the last stage to the first), all-reduce, all-gather, send and receive. |
| `awq.py` | Reads the safetensors checkpoint, unpacks AWQ's 4-bit weights, cuts tensor-parallel shards (whole heads or column blocks; row blocks of whole quantization groups) and multiplies with PyTorch's own INT4 kernel (`torch.ops.aten._weight_int4pack_mm`, tinygemm). AWQ's `(q - z) * s` maps exactly onto tinygemm's `(q - 8) * s + zero` with `zero = (8 - z) * s`. |
| `qwen3.py` | One process's shard of Qwen3: attention (grouped-query, per-head q/k norms, RoPE, KV cache) and MLP, split Megatron-style (q/k/v and gate/up by columns, o and down by rows, an all-reduce after each), vocab-parallel embedding and output layer, and its pipeline stage's layers. |
| `run.py` | Starts one process per shard and runs the schedule: prompts flow through the stages as micro-batches (or as one batch, `--batched`), the last stage hands each sampled token back to the first, greedy decoding, timings. |
| `nccl_multirank.py` | NCCL with several ranks on one GPU: checks an all-reduce and times it. |
| `test_awq.py` | INT4 against float32 on random and real layers, and shards against the whole layer. |
| `run.sh` | Starts the MPS daemon, preloads the newer NCCL and turns the switch on, runs one entry point. |
| `gpu-run.sh`, `run-all.sh`, `summarize.py` | For Kubernetes: run one entry point in a short-lived GPU pod (admitted by Kueue); run every layout in both modes; print the results table. |
| `vllm_one_gpu.py` | vLLM with tensor parallelism on one GPU: the ranks started by hand (`external_launcher`), every one on device 0. |
| `vllm_ray_one_gpu.py` | vLLM with pipeline (and tensor) parallelism on one GPU through Ray: a placement group with a fraction of the GPU per rank, the engine in a Ray actor inside it. |
| `10-nvidia-device-plugin.yaml`, `20-kueue-gpu.yaml`, `30-model-cache.yaml`, `40-vllm-ray.yaml` | The GPU node's RuntimeClass and device plugin; a namespace `tp-pp` and a Kueue queue for the GPU; the model cache volume and its download Job (the model, `tokenizers`, `safetensors`, NCCL 2.30+); Ray for the vLLM runs. |

## Run it on Kubernetes

One node with an NVIDIA GPU of 16 GB or more (the whole model peaks at 10.3 GB), the NVIDIA driver and Container
Toolkit on it, and [Kueue](https://kueue.sigs.k8s.io) (v0.21 here) with its pod integration.

```
# on the GPU node: register the NVIDIA runtime with containerd
sudo nvidia-ctk runtime configure --runtime=containerd && sudo systemctl restart containerd

kubectl label node <gpu-node> node.pradeepr.cloud/pool=gpu
kubectl apply -f 10-nvidia-device-plugin.yaml        # RuntimeClass nvidia + device plugin
kubectl apply -f 20-kueue-gpu.yaml                   # namespace tp-pp, ClusterQueue tp-pp, LocalQueue gpu
kubectl apply -f 30-model-cache.yaml                 # about 15 minutes
kubectl -n tp-pp wait --for=condition=complete job/tp-pp-download --timeout=60m

./gpu-run.sh nccl_multirank.py 4                     # 4 ranks on one GPU
./gpu-run.sh run.py --tp 2 --pp 2 --batched          # one layout
./run-all.sh                                         # every layout, both modes, then the table
```

`gpu-run.sh` settings (environment): `NS`, `QUEUE`, `IMG` (any image with PyTorch 2.5+ and CUDA), `PVC`,
`NODE_POOL`, `GPU_RUN_KUBECONFIG`, `MPS=0` (no MPS), and `POD_ENV="K=V ..."` for extra environment.

On a machine with the GPU instead: `pip install "tokenizers<1" safetensors "nvidia-nccl-cu12>=2.30"`, download
[Qwen/Qwen3-14B-AWQ](https://huggingface.co/Qwen/Qwen3-14B-AWQ), then
`MODEL=<checkpoint> PYLIB=<site-packages> NCCL_LIB=<.../nvidia/nccl/lib/libnccl.so.2> sh run.sh run.py --tp 4`.

## Results

RTX 4090, NCCL 2.32.7, 4 prompts, 48 new tokens each, greedy decoding. Decode throughput in tokens per second.
*Micro-batches*: each prompt is its own micro-batch, so pipeline stages work on different prompts at once.
*Batched*: the four prompts decode together as one batch.

| Layout | Stands for | Processes | Weights per process | Micro-batches (tokens/s) | Batched (tokens/s) |
|---|---|---|---|---|---|
| Unsplit | one GPU | 1 | 10.13 GB | 70.9 | **192.9** |
| PP=4 | 4 machines x 1 GPU | 4 | 1.75-3.31 GB | 100.6 | 153.3 |
| TP=2 x PP=2 | 2 machines x 2 GPUs | 4 | 2.53 GB | 80.7 | 189.3 |
| TP=4 | 1 machine x 4 GPUs | 4 | 2.53 GB | 55.1 | 130.6 |
| TP=4 x PP=4 | 4 machines x 4 GPUs | 16 | 0.44-0.83 GB | 63.8 | 78.3 |
| TP=4, no MPS | | 4 | 2.53 GB | | 1.9 |

* **Tensor parallelism belongs inside one machine.** It all-reduces after every attention and MLP block, 80
  times per decode step for 40 layers, so it needs fast links between GPUs (NVLink). Machines are scaled out with
  pipeline stages or whole copies of the model; hence the "stands for" column.
* **MPS is required, not just faster.** Without it the GPU time-slices the processes, and NCCL's kernels, which
  wait on the GPU for their peers, wait for the peer's next turn: 1.9 tokens/s.
* **16 ranks need smaller communicators.** NCCL's defaults ran the GPU out of memory ("Failed to CUDA calloc");
  `NCCL_MAX_CTAS=1 NCCL_BUFFSIZE=1048576` fit (`run-all.sh` sets them above four ranks).
* **Pipeline parallelism needs micro-batches.** With one micro-batch only one stage works at a time, on its own
  quarter of the GPU (153 against 193); with four, the stages overlap and PP=4 beats the unsplit model taking the
  prompts one at a time (101 against 71).
* **The first and last stages are heavier.** They also hold the embedding and the output layer, 1.55 GB each.
* **Answers match.** Every layout gives the unsplit model's answers; in two batched runs one answer takes a
  different turn at its 30th token, a near-tie tipped by a different rounding order.
* **On one GPU, the unsplit model wins**, narrowly against TP=2 x PP=2. With real GPUs every piece brings its own
  memory and bandwidth, which is where the parallelisms pay.

## The same layouts in vLLM

vLLM 0.36 (`vllm/vllm-openai:v0.36.0`) ships NCCL 2.32, so its ranks can share the GPU too, with
`NCCL_MULTI_RANK_GPU_ENABLE=1`. What it takes:

* **Tensor parallelism alone** (`vllm_one_gpu.py`): start the ranks by hand with `distributed_executor_backend=
  "external_launcher"` and `LOCAL_RANK=0` for every one. This can't do pipeline parallelism ("pipeline parallelism
  with external_launcher" is rejected: the model runner doesn't keep the ranks in step).
* **Pipeline parallelism, through Ray** (`vllm_ray_one_gpu.py`). With no placement group around it, vLLM asks Ray for
  `{GPU: 1.0}` per rank and waits forever on a one-GPU node. So the script creates the placement group itself, with
  `{GPU: 1/world}` per rank, sets `VLLM_RAY_PER_WORKER_GPUS` to match, and runs the engine inside a Ray actor in
  that group, in-process (`VLLM_ENABLE_V1_MULTIPROCESSING=0`: an engine subprocess wouldn't see the group).
* **Memory, either way:** `kv_cache_memory_bytes` per rank and `gpu_memory_utilization` = the rank's share. vLLM's
  profiling counts the other ranks' memory on the same GPU as its own ("No available memory for the cache blocks"),
  and its start-up check compares the share with the GPU's free memory.
* **Four ranks:** `NCCL_MAX_CTAS=1 NCCL_BUFFSIZE=1048576`, as above.

Results: decode throughput, tokens generated per second over the same four prompts (48 each), batched, through Ray.
*Eager*: every kernel launched by the CPU; *CUDA graphs*: each decoding step recorded once and replayed.

| Layout | Ray workers | Eager (tokens/s) | CUDA graphs (tokens/s) |
|---|---|---|---|
| Unsplit | 1 x 1 GPU | 228.7 | **358.0** |
| PP=2 | 2 x 0.5 GPU | 331.8 | 347.6 |
| PP=4 | 4 x 0.25 GPU | 291.0 | 305.9 |
| TP=2 | 2 x 0.5 GPU | 172.9 | 325.9 |
| TP=4 | 4 x 0.25 GPU | 173.7 | 314.4 |
| TP=2 x PP=2 | 4 x 0.25 GPU | 289.9 | 317.9 |

With CUDA graphs off, a batch of four is limited by the CPU launching kernels one at a time, and pipeline stages in
separate processes share that work, so PP looked faster than the unsplit model; with CUDA graphs on, the unsplit
model is fastest, as it should be on one GPU, and every split lands within 15% of it (306 to 348). TP=2 and TP=4 with `external_launcher` (`vllm_one_gpu.py`, eager)
gave 181 and 180.

An earlier version used hand-written collectives over CUDA IPC (`ipccomm.py`, in this repository's history), before
NCCL's multi-rank mode turned up; NCCL's all-reduce is 3 to 8 times faster (17 us against 136 for one token's
hidden state on the 4090).
