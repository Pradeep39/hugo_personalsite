"""vLLM with tensor and/or pipeline parallelism on ONE GPU: one process per rank, every rank on cuda:0, each an MPS
client with 1/world of the SMs, NCCL with several ranks per GPU (NCCL 2.30+, NCCL_MULTI_RANK_GPU_ENABLE=1).

vLLM's "external_launcher" executor lets us start the ranks ourselves (as torchrun would), so each can be told its
local device is 0. python3 vllm_one_gpu.py --tp 2 --pp 1     (through run.sh: MPS daemon, newer NCCL preloaded)
"""
import argparse
import os
import time

import torch.multiprocessing as mp

PROMPTS = [
    "Explain tensor parallelism in two sentences.",
    "What is the capital of New Jersey? Answer in one sentence.",
    "Write a haiku about a cluster of Raspberry Pis.",
    "Name three uses of a GPU other than gaming, one line each.",
]


def rank_main(r, a, q):
    world = a.tp * a.pp
    os.environ.update(RANK=str(r), LOCAL_RANK="0", WORLD_SIZE=str(world), MASTER_ADDR="127.0.0.1",
                      MASTER_PORT="29561", CUDA_MPS_ACTIVE_THREAD_PERCENTAGE=str(max(1, 100 // world)),
                      VLLM_ENABLE_V1_MULTIPROCESSING="0")
    try:
        from vllm import LLM, SamplingParams
        t0 = time.perf_counter()
        llm = LLM(model=os.environ.get("MODEL", "/models/Qwen3-14B-AWQ"), tensor_parallel_size=a.tp,
                  pipeline_parallel_size=a.pp, distributed_executor_backend="external_launcher",
                  gpu_memory_utilization=a.mem / world, max_model_len=4096, max_num_seqs=8,
                  # each rank's own KV cache size: vLLM's profiling counts the other ranks' memory on the same GPU
                  # as its own and finds nothing left, so the size is given instead of worked out
                  kv_cache_memory_bytes=int(a.kv_gib * 2**30),
                  disable_custom_all_reduce=True, enforce_eager=a.eager, seed=0)
        load = time.perf_counter() - t0
        sp = SamplingParams(temperature=0, max_tokens=48, ignore_eos=True)
        msgs = [[{"role": "user", "content": p}] for p in PROMPTS]
        kw = dict(chat_template_kwargs={"enable_thinking": False}, use_tqdm=False)
        llm.chat(msgs, sp, **kw)                              # warm-up
        t0 = time.perf_counter()
        outs = llm.chat(msgs, sp, **kw)
        dt = time.perf_counter() - t0
        n = sum(len(o.outputs[0].token_ids) for o in outs)
        q.put((r, None, load, dt, n, [o.outputs[0].text for o in outs]))
    except Exception as e:
        import traceback
        q.put((r, f"{type(e).__name__}: {e}"[:600] + "\n" + traceback.format_exc()[-1500:], 0, 0, 0, None))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tp", type=int, default=1)
    ap.add_argument("--pp", type=int, default=1)
    ap.add_argument("--mem", type=float, default=0.85, help="GPU memory for all ranks together, as a fraction")
    ap.add_argument("--kv-gib", type=float, default=2.0, help="KV cache per rank, GiB")
    ap.add_argument("--graphs", dest="eager", action="store_false", help="use CUDA graphs (default: eager)")
    a = ap.parse_args()
    mp.set_start_method("spawn")
    q = mp.Queue()
    world = a.tp * a.pp
    ps = [mp.Process(target=rank_main, args=(r, a, q)) for r in range(world)]
    [p.start() for p in ps]
    res = sorted((q.get(timeout=1800) for _ in ps), key=lambda x: x[0])
    [p.join(timeout=120) for p in ps]
    for r, err, load, dt, n, texts in res:
        if err:
            print(f"RESULT rank {r} FAILED: {err}")
    ok = [x for x in res if not x[1]]
    if ok:
        r, _, load, dt, n, texts = ok[0]
        print(f"RESULT vllm tp={a.tp} pp={a.pp}: {world} ranks on one GPU, load {load:.0f} s, "
              f"{n} tokens in {dt:.2f} s = {n / dt:.1f} tokens/s (4 prompts batched, greedy)")
        for p, t in zip(PROMPTS, texts or []):
            print(f"RESULT A: {t[:160]!r}")
