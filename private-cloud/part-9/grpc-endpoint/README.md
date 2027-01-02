# A gRPC endpoint for any model, on fractions of one GPU

`endpoint.sh up <name> --model <model> --tp N --pp N` provisions a gRPC endpoint for a Hugging Face model (or a
local path) on a Kubernetes GPU node, with N x N vLLM ranks each on a fraction of the GPU (0.25 by default): tensor
and pipeline parallelism inside one GPU, as if it were a cluster of smaller ones.

```
Service <name>.llm:50051 (gRPC: vllm.grpc.engine.VllmEngine, grpc.health.v1.Health, reflection)
  Deployment <name>: one pod with the whole GPU, admitted by Kueue (LocalQueue gpu)
    MPS daemon                       the ranks' kernels run side by side, each with its share of the SMs
    Ray head (one node)              a placement group of TP x PP bundles of {GPU: 0.25}
    vLLM gRPC server (serve.py)      the engine gets that placement group: one rank per bundle
      rank 0 .. TP*PP-1              NCCL between them, several ranks on one GPU (NCCL 2.30+, as vLLM 0.36 ships)
```

| File | What it is |
|---|---|
| `10-nvidia-device-plugin.yaml` | The GPU node's RuntimeClass `nvidia` and the NVIDIA device plugin. |
| `20-llm-namespace.yaml` | Namespace `llm` (labelled for Kueue) and a Kueue queue with a quota of one GPU. |
| `30-llm-cache.yaml` | The cache volume (Hugging Face downloads, and the packages the vLLM image lacks) and the Job that installs those packages: Ray 2.61 and vLLM's gRPC service (smg-grpc-servicer 0.19, grpcio 1.86). |
| `endpoint.sh` | `up`, `status`, `logs`, `test`, `down`. |
| `serve.py` | The launcher: the placement group of TP x PP fractional bundles, then vLLM's own gRPC server with that group. |
| `entrypoint.sh` | The container's entry point: MPS, a one-node Ray cluster, then `serve.py`. |
| `client.py` | Health, model info and a streamed generation, decoded with the model's own tokenizer. |

## Use it

```
kubectl apply -f 10-nvidia-device-plugin.yaml                # once per GPU node (after nvidia-ctk, see below)
kubectl apply -f 20-llm-namespace.yaml -f 30-llm-cache.yaml
kubectl -n llm wait --for=condition=complete job/llm-setup --timeout=30m

./endpoint.sh up qwen3-14b --model Qwen/Qwen3-14B-AWQ --tp 2 --pp 2     # 4 ranks x 0.25 GPU
./endpoint.sh test qwen3-14b
./endpoint.sh down qwen3-14b
```

`up` options: `--tp`, `--pp`, `--gpu-fraction` (per rank; TP x PP x fraction must be at most 1), and after `--`
any vLLM engine argument (`--max-model-len`, `--quantization`, ...); `serve.py` adds `--kv-gib` (KV cache per rank,
default 1) and `--eager`. Settings (environment): `NS`, `QUEUE`, `PVC`, `NODE_POOL`, `IMG`, `CPU`, `MEMORY`,
`HF_TOKEN_SECRET` (a Secret with key `token`, for gated models).

## What it takes, and why

* **Fractions of a GPU per rank.** vLLM's Ray executor asks Ray for a whole GPU per rank unless it is given a
  placement group; `serve.py` creates one with TP x PP bundles of `{GPU: fraction}` and sets it in vLLM's
  configuration (`parallel_config.placement_group`) before the engine starts.
* **The engine process is spawned** (`VLLM_WORKER_MULTIPROC_METHOD=spawn`): forked, it would inherit the launcher's
  Ray connection, which doesn't survive a fork ("Missing :authority header", then a hang).
* **Memory per rank.** vLLM measures free memory as if it had the GPU to itself, so each rank gets its share
  (`--gpu-memory-utilization` = 0.9 x fraction) and a given KV cache size (`--kv-cache-memory-bytes`).
* **NCCL with several ranks on one GPU**: NCCL 2.30+ and `NCCL_MULTI_RANK_GPU_ENABLE=1`; above two ranks, one
  channel and 1 MB buffers per communicator (`NCCL_MAX_CTAS=1`, `NCCL_BUFFSIZE=1048576`).
* **MPS**, or NCCL's kernels wait on each other's time slices.
* **Ray 2.61 requires a cluster token**: `entrypoint.sh` generates one for the pod.
* **vLLM's gRPC service is the Python servicer** (`SMG_VLLM_SERVICER_IMPL=python`): smg-grpc-servicer can also start a
  Rust server, from a package (`smg`) that isn't installed here.
* **Kueue only manages pods in namespaces its `managedJobsNamespaceSelector` picks** (here, label
  `kueue-managed=true`).
