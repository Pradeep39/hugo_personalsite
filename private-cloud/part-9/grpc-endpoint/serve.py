"""A gRPC endpoint for any vLLM model, with TP x PP ranks each on a fraction of one GPU.

vLLM 0.36 serves gRPC itself (`vllm serve --grpc`: the VllmEngine service of smg-grpc-proto, with gRPC health
checking and reflection). What it can't do alone is put several ranks on one GPU: its Ray executor asks for a
whole GPU per rank. So this launcher:

  1. joins the Ray cluster started next to it (RAY_ADDRESS), and creates a placement group of TP x PP bundles of
     --gpu-fraction of a GPU each (0.25: four ranks share one GPU);
  2. builds vLLM's engine configuration from the usual engine arguments, with the Ray executor and each rank's
     memory share, and hands it that placement group (parallel_config.placement_group: vLLM uses it instead of
     making its own; the engine process gets it with the configuration);
  3. runs vLLM's own gRPC server (vllm.entrypoints.launchers.grpc_server.serve_grpc) unchanged.

Each rank is an MPS client limited to its fraction of the SMs, and NCCL 2.30+ (NCCL_MULTI_RANK_GPU_ENABLE=1, which
vLLM 0.36 ships) connects ranks on the same GPU.

  python3 serve.py --model Qwen/Qwen3-14B-AWQ --tp 2 --pp 2 [--gpu-fraction 0.25] [--port 50051] [engine args...]
"""
import argparse
import os
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="a Hugging Face model id or a local path")
    ap.add_argument("--tp", type=int, default=1, help="tensor-parallel ranks")
    ap.add_argument("--pp", type=int, default=1, help="pipeline-parallel stages")
    ap.add_argument("--gpu-fraction", type=float, default=0.25, help="GPU per rank")
    ap.add_argument("--port", type=int, default=50051)
    ap.add_argument("--max-model-len", type=int, default=8192)
    ap.add_argument("--kv-gib", type=float, default=1.0,
                    help="KV cache per rank, GiB: vLLM can't work it out itself with other ranks on the same GPU")
    ap.add_argument("--eager", action="store_true", help="no CUDA graphs (faster start, slower decoding)")
    a, engine_extra = ap.parse_known_args()
    world = a.tp * a.pp
    if world * a.gpu_fraction > 1.0 + 1e-9:
        sys.exit(f"{world} ranks x {a.gpu_fraction} GPU = {world * a.gpu_fraction:g} GPUs: more than the one GPU")

    # Every rank's environment: set before Ray starts its workers (they inherit it through the runtime env).
    env = {"VLLM_RAY_PER_WORKER_GPUS": str(a.gpu_fraction),
           "CUDA_MPS_ACTIVE_THREAD_PERCENTAGE": str(max(1, int(round(a.gpu_fraction * 100)))),
           "NCCL_MULTI_RANK_GPU_ENABLE": "1"}
    if world > 2:                       # NCCL's defaults are tuned for about two ranks per GPU
        env.setdefault("NCCL_MAX_CTAS", os.environ.get("NCCL_MAX_CTAS", "1"))
        env.setdefault("NCCL_BUFFSIZE", os.environ.get("NCCL_BUFFSIZE", "1048576"))
    for k in ("CUDA_MPS_PIPE_DIRECTORY", "HF_HOME", "HF_TOKEN", "PYTHONPATH", "NCCL_DEBUG"):
        if k in os.environ:
            env[k] = os.environ[k]
    # vLLM must spawn its engine process, not fork it: a forked child would inherit this process's Ray connection,
    # which doesn't survive a fork ("Missing :authority header", then a hang). Spawned, it connects to Ray afresh and
    # gets the placement group with the configuration.
    env["VLLM_WORKER_MULTIPROC_METHOD"] = "spawn"
    os.environ.update(env)

    import ray                                                             # noqa: E402
    from ray.util.placement_group import placement_group                   # noqa: E402

    ray.init(address=os.environ.get("RAY_ADDRESS", "auto"), runtime_env={"env_vars": env})
    pg = placement_group([{"GPU": a.gpu_fraction, "CPU": 1}] * world, strategy="PACK")
    ray.get(pg.ready(), timeout=300)
    print(f"placement group: {world} bundles of {a.gpu_fraction:g} GPU (tp={a.tp}, pp={a.pp})", flush=True)

    import uvloop                                                          # noqa: E402
    from vllm.engine.arg_utils import AsyncEngineArgs                      # noqa: E402
    from vllm.entrypoints.launchers import grpc_server                     # noqa: E402
    from vllm.utils.argparse_utils import FlexibleArgumentParser           # noqa: E402

    # vLLM's own gRPC server arguments, filled from ours
    parser = FlexibleArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=50051)
    parser = AsyncEngineArgs.add_cli_args(parser)
    cli = ["--model", a.model, "--host", "0.0.0.0", "--port", str(a.port),
           "--tensor-parallel-size", str(a.tp), "--pipeline-parallel-size", str(a.pp),
           "--distributed-executor-backend", "ray", "--disable-custom-all-reduce",
           "--max-model-len", str(a.max_model_len),
           # vLLM checks its memory share against the GPU's free memory at start-up: each rank asks for its fraction
           "--gpu-memory-utilization", f"{0.9 * a.gpu_fraction:.4f}"]
    if a.kv_gib:                        # vLLM's own estimate counts the other ranks' memory on the GPU as its own
        cli += ["--kv-cache-memory-bytes", str(int(a.kv_gib * 2**30))]
    if a.eager:
        cli += ["--enforce-eager"]
    args = parser.parse_args(cli + engine_extra)

    # Hand vLLM the placement group: it checks parallel_config.placement_group before making one of its own.
    _create = AsyncEngineArgs.create_engine_config


    def create_engine_config(self, *p, **k):
        cfg = _create(self, *p, **k)
        cfg.parallel_config.placement_group = pg
        return cfg


    AsyncEngineArgs.create_engine_config = create_engine_config
    uvloop.run(grpc_server.serve_grpc(args))


if __name__ == "__main__":      # the spawned engine process re-imports this file: nothing may run then
    main()
