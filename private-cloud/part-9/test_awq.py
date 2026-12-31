"""Tests for awq.py on the GPU: the INT4 kernel against the float32 reference, on random layers of Qwen3-14B's
shapes and, once downloaded, on real layers (whole and as shards: the shards must put the whole layer back together)."""
import os
import sys
import time

import torch

import awq

torch.manual_seed(0)
dev = "cuda"
ok = True


def compare(name, lin, W, m=16):
    global ok
    x = torch.randn(m, W.shape[0], device=dev, dtype=torch.bfloat16)
    ref = x.float() @ W.to(dev)
    got = lin(x).float()
    rel = ((got - ref).norm() / ref.norm()).item()
    passed = rel < 1e-2
    ok &= passed
    print(f"RESULT {name}: {W.shape[0]}x{W.shape[1]} relative error {rel:.2e} {'PASS' if passed else 'FAIL'}")
    return x, got


# random layers with the checkpoint's packing, at the sizes the shards will have
for k, n in [(5120, 5120), (5120, 1280), (5120, 256), (1280, 5120), (17408, 5120), (4352, 5120), (5120, 4352)]:
    qi = torch.randint(0, 16, (k, n // 8, 8), dtype=torch.int32)
    packed = torch.zeros(k, n // 8, dtype=torch.int32)
    for j in range(8):                                    # pack the logical column j at nibble AWQ_REVERSE[j]
        packed |= qi[..., j] << (4 * awq.AWQ_REVERSE[j])
    q = awq.unpack(packed)
    assert torch.equal(q, qi.reshape(k, n).to(torch.uint8)), "unpack order"
    z = torch.randint(0, 16, (k // awq.GROUP, n), dtype=torch.uint8)
    s = (torch.rand(k // awq.GROUP, n) * 0.02 + 0.001).half()
    compare(f"random", awq.Int4Linear(q, z, s, dev), awq.dequantize(q, z, s))

path = os.environ.get("MODEL", "/models/Qwen3-14B-AWQ")
if os.path.exists(os.path.join(path, "model.safetensors.index.json")):
    ck = awq.Checkpoint(path)
    print("RESULT config", {k: ck.config.get(k) for k in ("hidden_size", "num_hidden_layers", "num_attention_heads",
          "num_key_value_heads", "head_dim", "intermediate_size", "vocab_size", "rope_theta", "tie_word_embeddings")},
          ck.config.get("quantization_config"))
    for prefix, split in [("model.layers.0.self_attn.q_proj", "col"), ("model.layers.20.mlp.down_proj", "row"),
                          ("model.layers.39.self_attn.o_proj", "row"), ("model.layers.5.mlp.gate_proj", "col")]:
        q, z, s = (awq.unpack(ck.get(prefix + t)) if t != ".scales" else ck.get(prefix + t)
                   for t in (".qweight", ".qzeros", ".scales"))
        W = awq.dequantize(q, z, s)
        x, whole = compare(prefix, ck.linear(prefix, dev), W)
        for parts in (2, 4):                               # shards put back together = the whole layer
            shards = [ck.linear(prefix, dev, split, r, parts) for r in range(parts)]
            if split == "col":
                got = torch.cat([sh(x).float() for sh in shards], dim=-1)
            else:
                xs = x.chunk(parts, dim=-1)
                got = sum(sh(xi.contiguous()).float() for sh, xi in zip(shards, xs))
            rel = ((got - whole).norm() / whole.norm()).item()
            ok &= rel < 1e-2
            print(f"RESULT {prefix} {split}-split into {parts}: vs whole {rel:.2e} {'PASS' if rel < 1e-2 else 'FAIL'}")
    lin = ck.linear("model.layers.10.mlp.up_proj", dev)
    x = torch.randn(1, lin.k, device=dev, dtype=torch.bfloat16)
    for _ in range(20):
        lin(x)
    torch.cuda.synchronize(); t0 = time.perf_counter()
    for _ in range(200):
        lin(x)
    torch.cuda.synchronize()
    us = (time.perf_counter() - t0) / 200 * 1e6
    print(f"RESULT up_proj 5120x17408, one token: {us:.0f} us ({lin.nbytes / us / 1e3:.0f} GB/s of weights)")
else:
    print("RESULT real layers skipped: checkpoint not downloaded yet")
print("RESULT", "ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
