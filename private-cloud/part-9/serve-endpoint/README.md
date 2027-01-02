# An OpenAI-compatible endpoint for any model, on fractions of one GPU

`endpoint.sh up <name> --model <model> --tp N --pp N` provisions an OpenAI-compatible endpoint for a Hugging Face
model (or a local path) on a Kubernetes GPU node with Ray Serve LLM, with N x N vLLM ranks each on a fraction of the
GPU (0.25 by default): tensor and pipeline parallelism inside one GPU, as if it were a cluster of smaller ones.

```
Service <name>.llm:8000   OpenAI API: /v1/chat/completions, /v1/completions, /v1/models
  Deployment <name>: one pod with the whole GPU, admitted by Kueue (LocalQueue gpu)
    MPS daemon                       the ranks' kernels run side by side, each with its share of the SMs
    Ray head (one node)
      Ray Serve: HTTP proxy -> OpenAI ingress -> LLMServer replica
        the replica's placement group: TP x PP bundles of {GPU: 0.25}
        vLLM engine, one rank per bundle, NCCL between them (several ranks on one GPU: NCCL 2.30+)
```

| File | What it is |
|---|---|
| `10-nvidia-device-plugin.yaml` | The GPU node's RuntimeClass `nvidia` and the NVIDIA device plugin. |
| `20-llm-namespace.yaml` | Namespace `llm` (labelled for Kueue) and a Kueue queue with a quota of one GPU. |
| `30-llm-cache.yaml` | The cache volume for Hugging Face downloads, and a Job that pulls Ray's LLM image onto the GPU node ahead of time (about 12 GB: Ray Serve LLM 2.61, vLLM 0.34, NCCL 2.31). |
| `endpoint.sh` | `up`, `status`, `logs`, `test`, `down`. |
| `serve_llm.py` | The launcher: a Ray Serve LLM configuration (`LLMConfig`) with the replica's placement group of TP x PP fractional bundles, then the OpenAI app. |
| `entrypoint.sh` | The container's entry point: MPS, a one-node Ray cluster, then `serve_llm.py`. |
| `client.py` | The model list and one streamed chat completion, timed; standard library only. |

## Use it

```
kubectl apply -f 10-nvidia-device-plugin.yaml                # once per GPU node (after nvidia-ctk)
kubectl apply -f 20-llm-namespace.yaml -f 30-llm-cache.yaml
kubectl -n llm wait --for=condition=complete job/llm-image --timeout=60m   # the image download: ~18 min here

./endpoint.sh up qwen3-14b --model Qwen/Qwen3-14B-AWQ --tp 2 --pp 2     # 4 ranks x 0.25 GPU
./endpoint.sh test qwen3-14b
./endpoint.sh down qwen3-14b
```

`up` options: `--tp`, `--pp`, `--gpu-fraction` (per rank; TP x PP x fraction must be at most 1), and after `--`
the launcher's own: `--name` (the model name clients ask for; default the model id), `--max-model-len` (8192),
`--kv-gib` (KV cache per rank, 1), `--eager`. Settings (environment): `NS`, `QUEUE`, `PVC`, `NODE_POOL`, `IMG`,
`CPU`, `MEMORY`, `HF_TOKEN_SECRET` (a Secret with key `token`, for gated models).

## What it takes, and why

* **Fractions of a GPU per rank:** Ray Serve LLM gives each replica a placement group from `placement_group_config`;
  with TP x PP bundles of `{GPU: fraction}`, vLLM places one rank per bundle, all on the one GPU.
* **Memory per rank:** vLLM measures free memory as if it had the GPU to itself, so each rank gets its share
  (`gpu_memory_utilization` = 0.9 x fraction) and a given KV cache size (`kv_cache_memory_bytes`).
* **NCCL with several ranks on one GPU:** NCCL 2.30+ (the image has 2.31) and `NCCL_MULTI_RANK_GPU_ENABLE=1`; above
  two ranks, one channel and 1 MB buffers per communicator (`NCCL_MAX_CTAS=1`, `NCCL_BUFFSIZE=1048576`).
* **MPS**, or NCCL's kernels wait on each other's time slices.
* **Ray 2.61 requires a cluster token:** `entrypoint.sh` generates one for the pod.
* **Kueue only manages pods in namespaces its `managedJobsNamespaceSelector` picks** (here, label
  `kueue-managed=true`).
