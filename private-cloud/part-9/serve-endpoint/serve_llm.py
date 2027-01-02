"""An OpenAI-compatible endpoint for any vLLM model with Ray Serve LLM, TP x PP ranks each on a fraction of one GPU.

Ray Serve LLM (ray.serve.llm) runs vLLM as a Serve deployment behind an OpenAI-compatible router:
/v1/chat/completions, /v1/completions, /v1/models on port 8000. Each replica gets a placement group, here TP x PP
bundles of --gpu-fraction of a GPU each (0.25: four ranks share one GPU), and vLLM places one rank per bundle.
Each rank is an MPS client limited to that share of the SMs; NCCL 2.30+ (NCCL_MULTI_RANK_GPU_ENABLE=1, which the
Ray LLM image's NCCL 2.31 supports) connects ranks on the same GPU.

  python serve_llm.py --model Qwen/Qwen3-14B-AWQ --tp 2 --pp 2 [--gpu-fraction 0.25] [--name qwen3-14b]
"""
import argparse
import os
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="a Hugging Face model id or a local path")
    ap.add_argument("--name", default=None, help="the model name clients ask for (default: the model id)")
    ap.add_argument("--tp", type=int, default=1, help="tensor-parallel ranks")
    ap.add_argument("--pp", type=int, default=1, help="pipeline-parallel stages")
    ap.add_argument("--gpu-fraction", type=float, default=0.25, help="GPU per rank")
    ap.add_argument("--max-model-len", type=int, default=8192)
    ap.add_argument("--kv-gib", type=float, default=1.0,
                    help="KV cache per rank, GiB: vLLM can't work it out itself with other ranks on the same GPU")
    ap.add_argument("--eager", action="store_true", help="no CUDA graphs (faster start, slower decoding)")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    world = a.tp * a.pp
    if world * a.gpu_fraction > 1.0 + 1e-9:
        sys.exit(f"{world} ranks x {a.gpu_fraction} GPU = {world * a.gpu_fraction:g} GPUs: more than the one GPU")

    # every rank's environment (Ray passes it to the replica and vLLM's workers)
    env = {"NCCL_MULTI_RANK_GPU_ENABLE": "1",
           "CUDA_MPS_ACTIVE_THREAD_PERCENTAGE": str(max(1, int(round(a.gpu_fraction * 100)))),
           "VLLM_RAY_PER_WORKER_GPUS": str(a.gpu_fraction)}
    if world > 2:                   # NCCL's defaults are tuned for about two ranks per GPU
        env["NCCL_MAX_CTAS"] = os.environ.get("NCCL_MAX_CTAS", "1")
        env["NCCL_BUFFSIZE"] = os.environ.get("NCCL_BUFFSIZE", "1048576")
    for k in ("CUDA_MPS_PIPE_DIRECTORY", "HF_HOME", "HF_TOKEN", "NCCL_DEBUG"):
        if os.environ.get(k):
            env[k] = os.environ[k]

    import ray
    from ray import serve
    from ray.serve.llm import LLMConfig, build_openai_app

    ray.init(address=os.environ.get("RAY_ADDRESS", "auto"), runtime_env={"env_vars": env})
    llm = LLMConfig(
        model_loading_config={"model_id": a.name or a.model, "model_source": a.model},
        engine_kwargs={
            "tensor_parallel_size": a.tp, "pipeline_parallel_size": a.pp,
            "max_model_len": a.max_model_len,
            "disable_custom_all_reduce": True,
            # vLLM measures free memory as if it had the GPU to itself: each rank gets its share, and a KV size
            "gpu_memory_utilization": round(0.9 * a.gpu_fraction, 4),
            "kv_cache_memory_bytes": int(a.kv_gib * 2**30),
            "enforce_eager": a.eager,
        },
        # one bundle per rank, a fraction of the GPU each: the num_gpus=0.25 idea
        placement_group_config={"bundles": [{"GPU": a.gpu_fraction, "CPU": 1}] * world, "strategy": "PACK"},
        deployment_config={"num_replicas": 1},
        runtime_env={"env_vars": env},
    )
    serve.start(http_options={"host": "0.0.0.0", "port": a.port})
    # serve.run returns once the app is RUNNING: the vLLM replica has loaded the model. Only then is the endpoint
    # ready (the OpenAI ingress lists the model at /v1/models earlier, from its configuration), so the pod's
    # readiness probe looks for this file.
    serve.run(build_openai_app({"llm_configs": [llm]}), blocking=False)
    open("/tmp/serve-ready", "w").write("ready\n")
    print("endpoint ready: the model is loaded and serving", flush=True)
    import time
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
