"""vLLM pipeline (and tensor) parallelism on ONE GPU through Ray.

vLLM's Ray executor creates its placement group with one whole GPU per rank ({GPU: 1.0}) unless it runs inside a
placement group already: then it uses that group's bundles. So this script creates the group itself, with a
fraction of the GPU per rank ({GPU: 1/world}: the num_gpus=0.25 idea), and runs the vLLM engine inside a Ray actor
placed in it, in-process (VLLM_ENABLE_V1_MULTIPROCESSING=0: an engine subprocess wouldn't see the group). Each
worker then asks Ray for VLLM_RAY_PER_WORKER_GPUS of a GPU, all land on the one GPU, MPS runs their kernels side by
side, and NCCL 2.30+ (NCCL_MULTI_RANK_GPU_ENABLE=1) connects them. vLLM's external_launcher can't do PP.
python3 vllm_ray_one_gpu.py --tp 1 --pp 2
"""
import argparse
import os
import time

PROMPTS = [
    "Explain tensor parallelism in two sentences.",
    "What is the capital of New Jersey? Answer in one sentence.",
    "Write a haiku about a cluster of Raspberry Pis.",
    "Name three uses of a GPU other than gaming, one line each.",
]

ap = argparse.ArgumentParser()
ap.add_argument("--tp", type=int, default=1)
ap.add_argument("--pp", type=int, default=2)
ap.add_argument("--kv-gib", type=float, default=1.0, help="KV cache per rank, GiB")
ap.add_argument("--graphs", dest="eager", action="store_false", help="use CUDA graphs (default: eager)")
a = ap.parse_args()
world = a.tp * a.pp
frac = 1.0 / world
env = {"VLLM_RAY_PER_WORKER_GPUS": str(frac), "VLLM_ENABLE_V1_MULTIPROCESSING": "0",
       "CUDA_MPS_ACTIVE_THREAD_PERCENTAGE": str(max(1, 100 // world))}
for k in ("NCCL_MULTI_RANK_GPU_ENABLE", "CUDA_MPS_PIPE_DIRECTORY", "PYTHONPATH", "MODEL"):
    if k in os.environ:
        env[k] = os.environ[k]
os.environ.update(env)

import ray                                                                         # noqa: E402
from ray.util.placement_group import placement_group                               # noqa: E402
from ray.util.scheduling_strategies import PlacementGroupSchedulingStrategy        # noqa: E402

ray.init(num_gpus=1, include_dashboard=False, runtime_env={"env_vars": env})
pg = placement_group([{"GPU": frac, "CPU": 1}] * world, strategy="PACK")
ray.get(pg.ready(), timeout=120)
print(f"RESULT placement group ready: {world} bundles of GPU {frac:g}", flush=True)


@ray.remote(num_cpus=0, num_gpus=0)
class Engine:
    def run(self):
        from vllm import LLM, SamplingParams
        t0 = time.perf_counter()
        llm = LLM(model=os.environ.get("MODEL", "/models/Qwen3-14B-AWQ"), tensor_parallel_size=a.tp,
                  pipeline_parallel_size=a.pp, distributed_executor_backend="ray", max_model_len=4096,
                  max_num_seqs=8, kv_cache_memory_bytes=int(a.kv_gib * 2**30), disable_custom_all_reduce=True,
                  gpu_memory_utilization=0.85 / world,     # each worker's share: vLLM checks it against free memory
                  enforce_eager=a.eager, seed=0)
        load = time.perf_counter() - t0
        sp = SamplingParams(temperature=0, max_tokens=48, ignore_eos=True)
        msgs = [[{"role": "user", "content": p}] for p in PROMPTS]
        kw = dict(chat_template_kwargs={"enable_thinking": False}, use_tqdm=False)
        llm.chat(msgs, sp, **kw)                                                  # warm-up
        t0 = time.perf_counter()
        outs = llm.chat(msgs, sp, **kw)
        dt = time.perf_counter() - t0
        return load, dt, sum(len(o.outputs[0].token_ids) for o in outs), [o.outputs[0].text for o in outs]


e = Engine.options(scheduling_strategy=PlacementGroupSchedulingStrategy(
    pg, placement_group_capture_child_tasks=True)).remote()
load, dt, n, texts = ray.get(e.run.remote(), timeout=1500)
print(f"RESULT vllm+ray tp={a.tp} pp={a.pp} {'eager' if a.eager else 'CUDA graphs'}: {world} Ray workers at {frac:g} GPU each, load {load:.0f} s, "
      f"{n} tokens in {dt:.2f} s = {n / dt:.1f} tokens/s (4 prompts batched, greedy)", flush=True)
for t in texts:
    print(f"RESULT A: {t[:120]!r}", flush=True)
