"""Run Qwen3-14B-AWQ split TP x PP ways on one GPU: one process per shard (one MPS slice each), NCCL between them
(several ranks on one GPU: NCCL 2.30+ with NCCL_MULTI_RANK_GPU_ENABLE=1, see ncclcomm.py).

  python run.py --tp 4 --pp 1           # tensor parallelism only
  python run.py --tp 1 --pp 4           # pipeline parallelism only
  python run.py --tp 2 --pp 2           # both
  python run.py --tp 1 --pp 1           # the unsplit reference

Each of the PROMPTS is its own micro-batch. Greedy decoding, a fixed number of new tokens (so every rank follows
the same schedule), then the outputs are cut at the end-of-turn token. Prints the answers, the timings, and per
rank its weights, peak memory and communication.
"""
import argparse
import os
import time

import torch
import torch.multiprocessing as mp

import ncclcomm

MODEL = os.environ.get("MODEL", "/models/Qwen3-14B-AWQ")   # the checkpoint folder
PROMPTS = [
    "Explain tensor parallelism in two sentences.",
    "What is the capital of New Jersey? Answer in one sentence.",
    "Write a haiku about a cluster of Raspberry Pis.",
    "Name three uses of a GPU other than gaming, one line each.",
]


def chat(tok, text):
    s = f"<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"   # thinking off
    return tok.encode(s, add_special_tokens=False).ids


def rank_main(me, a, groups, prompts, results, barrier):
    world = a.tp * a.pp
    if a.mps_share:
        os.environ["CUDA_MPS_ACTIVE_THREAD_PERCENTAGE"] = str(max(1, 100 // world))  # this rank's slice of the SMs
    torch.set_num_threads(max(1, 8 // world))
    torch.cuda.set_device(0)
    import awq
    import qwen3
    stage, t = divmod(me, a.tp)
    H = 5120
    g = ncclcomm.connect(me, world, groups)
    tpg = g[f"tp{stage}"]
    nxt = g.get(f"pp{stage}.{t}")
    prv = g.get(f"pp{stage - 1}.{t}") if stage > 0 else None
    back = g.get(f"back.{t}")
    max_len = max(len(p) for p in prompts) + a.new + 1
    t0 = time.perf_counter()
    m = qwen3.Shard(awq.Checkpoint(MODEL), stage, a.pp, t, a.tp, max_len)
    if a.batched:                                 # one cache for the batch; each prompt prefills its own row
        batch_cache = m.new_cache(len(prompts))
        caches = [[(kc[i:i + 1], vc[i:i + 1]) for kc, vc in batch_cache] for i in range(len(prompts))]
    else:
        caches = [m.new_cache(1) for _ in prompts]
    torch.cuda.synchronize()
    load_s = time.perf_counter() - t0

    def step(k, i, tok, last_hand_off=True):
        """Micro-batch i at generation step k (0 = prefill): my stage's part. Returns the sampled token on the
        last stage."""
        n = len(prompts[i]) if k == 0 else 1
        pos = 0 if k == 0 else len(prompts[i]) + k - 1
        if m.first:
            if k == 0:
                ids = torch.tensor([prompts[i]], device="cuda")
            elif a.pp == 1:
                ids = tok.view(1, 1)
            else:
                ids = back.recv((1, 1), torch.int64)
            h = m.embed_tokens(ids, tpg)
        else:
            h = prv.recv((1, n, H), torch.bfloat16)
        h = m.forward(h, pos, caches[i], tpg)
        if not m.last:
            nxt.send(h)
            return None
        nt = m.logits(h, tpg).argmax(-1)          # greedy: identical on every tensor rank
        if a.pp > 1 and k != a.new and last_hand_off:   # stage 0 needs it for the next step
            back.send(nt.view(1, 1))
        return nt

    lens = torch.tensor([len(p) for p in prompts], device="cuda")

    def decode_batched(k, toks):
        """Generation step k >= 1 for the whole batch at once: one micro-batch of len(prompts) sequences."""
        B = len(prompts)
        pos = (lens + (k - 1), max(len(p) for p in prompts) + k)   # positions, and keys to attend (CPU side)
        if m.first:
            ids = toks.view(B, 1) if a.pp == 1 else back.recv((B, 1), torch.int64)
            h = m.embed_tokens(ids, tpg)
        else:
            h = prv.recv((B, 1, H), torch.bfloat16)
        h = m.forward(h, pos, batch_cache, tpg)
        if not m.last:
            nxt.send(h)
            return None
        nt = m.logits(h, tpg).argmax(-1)
        if a.pp > 1 and k != a.new:
            back.send(nt.view(B, 1))
        return nt

    def generate():
        return generate_batched() if a.batched else generate_sequential()

    def generate_sequential():
        out = [[] for _ in prompts]
        tok = [None] * len(prompts)
        marks = []
        for k in range(a.new + 1):
            for i in range(len(prompts)):
                nt = step(k, i, tok[i])
                if nt is not None:
                    tok[i] = nt
                    out[i].append(nt)
            if k == 0:
                torch.cuda.synchronize()
                marks.append(time.perf_counter())
        torch.cuda.synchronize()
        marks.append(time.perf_counter())
        return out, marks

    def generate_batched():
        out = [[] for _ in prompts]
        marks, first = [], []
        for i in range(len(prompts)):              # prefill: prompt by prompt (different lengths), into its row
            nt = step(0, i, None, last_hand_off=False)
            if nt is not None:
                first.append(nt)
        torch.cuda.synchronize()
        marks.append(time.perf_counter())
        toks = torch.cat(first) if m.last else None
        if m.last:
            for i, x in enumerate(first):
                out[i].append(x)
            if a.pp > 1:
                back.send(toks.view(-1, 1))
        for k in range(1, a.new + 1):
            nt = decode_batched(k, toks)
            if nt is not None:
                toks = nt
                for i in range(len(prompts)):
                    out[i].append(nt[i:i + 1])
        torch.cuda.synchronize()
        marks.append(time.perf_counter())
        return out, marks

    barrier.wait()                                # warm-up: kernels, caches, the comm buffers
    a_new, a.new = a.new, 4
    generate()
    a.new = a_new
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    barrier.wait()
    start = time.perf_counter()
    out, marks = generate()
    toks = [torch.stack(o).view(-1).tolist() for o in out] if m.last and t == 0 else None
    results.put(dict(rank=me, stage=stage, t=t, layers=(m.layer_ids[0], m.layer_ids[-1]), load_s=load_s,
                     prefill_s=marks[0] - start, total_s=marks[1] - start,
                     weights_gb=m.weight_bytes() / 1e9, peak_gb=torch.cuda.max_memory_allocated() / 1e9,
                     ops={n: grp.ops for n, grp in g.items()}, tokens=toks))
    barrier.wait()
    import torch.distributed as dist
    dist.destroy_process_group()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tp", type=int, default=1)
    ap.add_argument("--pp", type=int, default=1)
    ap.add_argument("--new", type=int, default=48, help="new tokens per prompt")
    ap.add_argument("--batched", action="store_true",
                    help="decode all prompts as one batch (one micro-batch) instead of one micro-batch each")
    ap.add_argument("--no-mps-share", dest="mps_share", action="store_false",
                    help="don't limit each rank to 1/world of the SMs")
    a = ap.parse_args()
    world = a.tp * a.pp
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(os.path.join(MODEL, "tokenizer.json"))
    prompts = [chat(tok, p) for p in PROMPTS]
    mp.set_start_method("spawn")
    groups = ncclcomm.plan_groups(a.tp, a.pp)
    results, barrier = mp.Queue(), mp.Barrier(world)
    print(f"RESULT layout tp={a.tp} pp={a.pp}: {world} processes, MPS share "
          f"{str(100 // world) + ' percent each' if a.mps_share else 'off'}; {len(prompts)} prompts "
          f"{'decoded as one batch' if a.batched else 'as micro-batches'}, "
          f"{a.new} new tokens each", flush=True)
    t0 = time.perf_counter()
    ps = [mp.Process(target=rank_main, args=(r, a, groups, prompts, results, barrier)) for r in range(world)]
    [p.start() for p in ps]
    rs = []
    while len(rs) < world:                        # collect, but give up as soon as a rank has died
        try:
            rs.append(results.get(timeout=5))
        except Exception:
            dead = [p for p in ps if p.exitcode not in (None, 0)]
            if dead:
                [p.kill() for p in ps if p.is_alive()]
                raise SystemExit(f"rank(s) {[ps.index(p) for p in dead]} died (exit codes {[p.exitcode for p in dead]})")
            if time.perf_counter() - t0 > 1800:
                raise SystemExit("no result after 30 minutes")
    rs.sort(key=lambda r: r["rank"])
    [p.join() for p in ps]
    total = max(r["total_s"] for r in rs)
    prefill = max(r["prefill_s"] for r in rs)
    gen = len(prompts) * a.new
    print(f"RESULT start-up {time.perf_counter() - t0 - total:.0f} s (load {max(r['load_s'] for r in rs):.0f} s)  "
          f"prefill {prefill * 1e3:.0f} ms  decode {gen / (total - prefill):.1f} tokens/s "
          f"({(total - prefill) / a.new * 1e3:.0f} ms per step of {len(prompts)} tokens)")
    for r in rs:
        print(f"RESULT rank {r['rank']:>2} stage {r['stage']} tp {r['t']} layers {r['layers'][0]}-{r['layers'][1]}: "
              f"weights {r['weights_gb']:.2f} GB, peak {r['peak_gb']:.2f} GB, ops " +
              ", ".join(f"{n} {o}" for n, o in r["ops"].items() if o))
    toks = next(r["tokens"] for r in rs if r["tokens"] is not None)
    eot = {tok.token_to_id("<|im_end|>"), tok.token_to_id("<|endoftext|>")}
    for p, ids in zip(PROMPTS, toks):
        cut = next((j for j, x in enumerate(ids) if x in eot), len(ids))
        print(f"RESULT Q: {p}\nRESULT A: {tok.decode(ids[:cut])!r}")
        print(f"RESULT ids {ids}")


if __name__ == "__main__":
    main()
