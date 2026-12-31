"""Qwen3-14B-AWQ's INT4 weights: read, cut into tensor-parallel shards, and multiply with PyTorch's own INT4 kernel.

AWQ (AutoAWQ "GEMM" format) stores a linear layer y = x @ W, W [in, out], as
  qweight int32 [in, out/8]        eight 4-bit weights per int32, in AWQ's interleaved order
  qzeros  int32 [in/128, out/8]    a 4-bit zero point per group of 128 input rows and output column, packed alike
  scales  fp16  [in/128, out]      a scale per group and column
and W = (q - z) * s. PyTorch's tinygemm kernel (torch.ops.aten._weight_int4pack_mm, CUDA, the kernel torchao uses)
computes W = (q - 8) * scale + zero with the same groups, so zero = (8 - z) * s carries AWQ over exactly; only the
scales and zeros are rounded to bfloat16.

A shard is cut from the unpacked 4-bit values: a column-parallel layer (q/k/v, gate/up) keeps a block of output
columns (whole heads), a row-parallel layer (o, down) a block of input rows that is a whole number of groups.
"""
import json
import os

import torch

GROUP = 128
AWQ_REVERSE = [0, 4, 1, 5, 2, 6, 3, 7]        # nibble position of logical column j within each int32
INNER_K_TILES = 8


def unpack(packed):
    """int32 [r, c/8] -> uint8 [r, c], 0..15, in logical column order."""
    shifts = torch.arange(0, 32, 4, dtype=torch.int32)
    v = (packed.unsqueeze(-1) >> shifts) & 0xF               # [r, c/8, 8]: nibble i of each int32
    return v[..., AWQ_REVERSE].reshape(packed.shape[0], -1).to(torch.uint8)


def dequantize(q, z, s):
    """The reference: W [in, out] in float32 from unpacked q [in, out], z [in/g, out] and scales s [in/g, out]."""
    zr = z.repeat_interleave(GROUP, 0).float()
    sr = s.repeat_interleave(GROUP, 0).float()
    return (q.float() - zr) * sr


class Int4Linear:
    """y = x @ W on the GPU with W kept in 4 bits (tinygemm)."""

    def __init__(self, q, z, s, device):
        k, n = q.shape                                       # in, out
        if k % (INNER_K_TILES * 16) or n % 8 or k % GROUP:
            raise ValueError(f"shape {k}x{n} doesn't fit tinygemm's tiles")
        self.k, self.n = k, n
        w = q.t().contiguous().to(torch.int32)               # [n, k]
        packed = ((w[:, ::2] << 4) | w[:, 1::2]).to(torch.uint8).to(device)   # two weights per byte: [n, k/2]
        self.w = torch.ops.aten._convert_weight_to_int4pack(packed, INNER_K_TILES)
        zero = (8.0 - z.float()) * s.float()
        self.sz = torch.stack([s.to(torch.bfloat16), zero.to(torch.bfloat16)], dim=-1).contiguous().to(device)
        self.nbytes = self.w.numel() * self.w.element_size() + self.sz.numel() * 2

    def __call__(self, x):
        y = torch.ops.aten._weight_int4pack_mm(x.reshape(-1, self.k), self.w, GROUP, self.sz)
        return y.view(*x.shape[:-1], self.n)


class Checkpoint:
    """The safetensors files of a Hugging Face checkpoint, opened lazily (memory-mapped)."""

    def __init__(self, path):
        from safetensors import safe_open
        self.path = path
        self.config = json.load(open(os.path.join(path, "config.json")))
        index = os.path.join(path, "model.safetensors.index.json")
        if os.path.exists(index):
            self.where = json.load(open(index))["weight_map"]
        else:
            self.where = None
        self._open, self._files = safe_open, {}

    def get(self, name):
        f = self.where[name] if self.where else "model.safetensors"
        if f not in self._files:
            self._files[f] = self._open(os.path.join(self.path, f), framework="pt", device="cpu")
        return self._files[f].get_tensor(name)

    def has(self, name):
        return name in self.where if self.where else name in self.get_names()

    def linear(self, prefix, device, split=None, rank=0, parts=1):
        """The INT4 layer prefix (e.g. model.layers.3.self_attn.q_proj), whole or one shard:
        split="col": output columns [rank/parts]; split="row": input rows [rank/parts]."""
        q, z, s = unpack(self.get(prefix + ".qweight")), unpack(self.get(prefix + ".qzeros")), self.get(prefix + ".scales")
        if split == "col":
            n = q.shape[1] // parts
            q, z, s = (t[:, rank * n:(rank + 1) * n] for t in (q, z, s))
        elif split == "row":
            k = q.shape[0] // parts
            if k % GROUP:
                raise ValueError(f"{prefix}: a row shard of {k} isn't whole groups of {GROUP}")
            g = k // GROUP
            q, z, s = q[rank * k:(rank + 1) * k], z[rank * g:(rank + 1) * g], s[rank * g:(rank + 1) * g]
        return Int4Linear(q.contiguous(), z.contiguous(), s.contiguous(), device)

    def dense(self, name, device, dtype=torch.bfloat16, rows=None):
        """A plain tensor (norms, embeddings, lm_head), optionally a block of rows (vocab-parallel)."""
        t = self.get(name)
        if rows is not None:
            t = t[rows[0]:rows[1]]
        return t.to(device=device, dtype=dtype).contiguous()
