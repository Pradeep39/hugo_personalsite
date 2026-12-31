"""Qwen3 (dense) split for tensor and pipeline parallelism: one shard per process.

A process is (stage s, tensor rank t). Pipeline parallelism gives stage s the layers [s*L/pp, (s+1)*L/pp); stage 0
also embeds the tokens and the last stage computes the logits. Tensor parallelism splits every layer of a stage
across its tp ranks, Megatron-style:
  attention   q/k/v column-parallel by heads: 40/tp query heads and 8/tp key/value heads each (GQA: every rank
              keeps its 5 query heads per KV head together), o_proj row-parallel, then an all-reduce
  MLP         gate/up column-parallel (17408/tp columns), down row-parallel, then an all-reduce
  embedding   vocab-parallel (151936/tp rows each, an all-reduce), lm_head vocab-parallel (an all-gather)
Norms are small and replicated. So a token costs 2 all-reduces per layer per stage and one hand-off per stage.
"""
import math

import torch
import torch.nn.functional as F


def rms_norm(x, w, eps):
    xf = x.float()
    return (xf * torch.rsqrt(xf.pow(2).mean(-1, keepdim=True) + eps)).to(x.dtype) * w


def rotate_half(x):
    a, b = x.chunk(2, dim=-1)
    return torch.cat((-b, a), dim=-1)


class Rope:
    def __init__(self, head_dim, theta, max_len, device):
        inv = 1.0 / (theta ** (torch.arange(0, head_dim, 2, device=device, dtype=torch.float32) / head_dim))
        f = torch.outer(torch.arange(max_len, device=device, dtype=torch.float32), inv)
        emb = torch.cat((f, f), dim=-1)
        self.cos, self.sin = emb.cos().to(torch.bfloat16), emb.sin().to(torch.bfloat16)

    def __call__(self, x, pos):                       # x [B, h, T, D]; pos an int, or a tensor [B] when T == 1
        if torch.is_tensor(pos):                      # a batch of sequences at different positions
            c, s = self.cos[pos].view(-1, 1, 1, x.shape[-1]), self.sin[pos].view(-1, 1, 1, x.shape[-1])
        else:
            T = x.shape[2]
            c, s = self.cos[pos:pos + T], self.sin[pos:pos + T]
        return x * c + rotate_half(x) * s


class Layer:
    def __init__(self, ck, i, cfg, t, tp, device):
        p = f"model.layers.{i}."
        self.hq, self.hkv, self.d = cfg["num_attention_heads"] // tp, cfg["num_key_value_heads"] // tp, cfg["head_dim"]
        self.eps = cfg["rms_norm_eps"]
        col = dict(device=device, split="col" if tp > 1 else None, rank=t, parts=tp)
        row = dict(device=device, split="row" if tp > 1 else None, rank=t, parts=tp)
        self.q, self.k, self.v = (ck.linear(p + f"self_attn.{n}_proj", **col) for n in "qkv")
        self.o = ck.linear(p + "self_attn.o_proj", **row)
        self.gate, self.up = ck.linear(p + "mlp.gate_proj", **col), ck.linear(p + "mlp.up_proj", **col)
        self.down = ck.linear(p + "mlp.down_proj", **row)
        self.ln1, self.ln2 = ck.dense(p + "input_layernorm.weight", device), ck.dense(p + "post_attention_layernorm.weight", device)
        self.qn, self.kn = ck.dense(p + "self_attn.q_norm.weight", device), ck.dense(p + "self_attn.k_norm.weight", device)

    def __call__(self, h, pos, cache, rope, tpg):
        """pos: the first position (an int), or for batched decode (positions [B], keys to attend)."""
        B, T, _ = h.shape
        pos, n = pos if isinstance(pos, tuple) else (pos, None)
        x = rms_norm(h, self.ln1, self.eps)
        q = rms_norm(self.q(x).view(B, T, self.hq, self.d), self.qn, self.eps).transpose(1, 2)
        k = rms_norm(self.k(x).view(B, T, self.hkv, self.d), self.kn, self.eps).transpose(1, 2)
        v = self.v(x).view(B, T, self.hkv, self.d).transpose(1, 2)
        q, k = rope(q, pos), rope(k, pos)
        kc, vc = cache
        if n is not None:                             # batched decode: row b writes at pos[b], sees keys 0..pos[b]
            rows = torch.arange(B, device=h.device)
            kc[rows, :, pos], vc[rows, :, pos] = k[:, :, 0], v[:, :, 0]
            mask = (torch.arange(n, device=h.device).view(1, n) <= pos.view(B, 1)).view(B, 1, 1, n)
            a = F.scaled_dot_product_attention(q, kc[:, :, :n], vc[:, :, :n], attn_mask=mask, enable_gqa=True)
        else:
            kc[:, :, pos:pos + T], vc[:, :, pos:pos + T] = k, v
            a = F.scaled_dot_product_attention(q, kc[:, :, :pos + T], vc[:, :, :pos + T], is_causal=T > 1,
                                               enable_gqa=True)
        h = h + tpg.all_reduce(self.o(a.transpose(1, 2).reshape(B, T, self.hq * self.d)))
        x = rms_norm(h, self.ln2, self.eps)
        return h + tpg.all_reduce(self.down(F.silu(self.gate(x)) * self.up(x)))


class Shard:
    """The part of Qwen3 one process holds: its stage's layers, each cut to its tensor rank."""

    def __init__(self, ck, stage, pp, t, tp, max_len, device="cuda"):
        cfg = ck.config
        self.cfg, self.stage, self.pp, self.t, self.tp = cfg, stage, pp, t, tp
        L = cfg["num_hidden_layers"]
        if L % pp or cfg["num_key_value_heads"] % tp:
            raise ValueError(f"{L} layers / pp={pp} or {cfg['num_key_value_heads']} KV heads / tp={tp} isn't whole")
        self.layer_ids = list(range(stage * L // pp, (stage + 1) * L // pp))
        self.layers = [Layer(ck, i, cfg, t, tp, device) for i in self.layer_ids]
        V, self.H = cfg["vocab_size"], cfg["hidden_size"]
        self.vshard = (t * V // tp, (t + 1) * V // tp)
        self.first, self.last = stage == 0, stage == pp - 1
        if self.first:
            self.embed = ck.dense("model.embed_tokens.weight", device, rows=self.vshard)
        if self.last:
            self.norm = ck.dense("model.norm.weight", device)
            name = "model.embed_tokens.weight" if cfg.get("tie_word_embeddings") else "lm_head.weight"
            self.lm_head = ck.dense(name, device, rows=self.vshard)
        self.rope = Rope(cfg["head_dim"], cfg["rope_theta"], max_len, device)
        self.max_len, self.device = max_len, device

    def new_cache(self, batch):
        hkv, d = self.cfg["num_key_value_heads"] // self.tp, self.cfg["head_dim"]
        return [(torch.zeros(batch, hkv, self.max_len, d, dtype=torch.bfloat16, device=self.device),
                 torch.zeros(batch, hkv, self.max_len, d, dtype=torch.bfloat16, device=self.device))
                for _ in self.layers]

    def embed_tokens(self, ids, tpg):                 # ids [B, T] -> [B, T, H]; vocab-parallel
        lo, hi = self.vshard
        inside = (ids >= lo) & (ids < hi)
        e = F.embedding((ids - lo).clamp(0, hi - lo - 1), self.embed) * inside.unsqueeze(-1).to(self.embed.dtype)
        return tpg.all_reduce(e)

    def forward(self, h, pos, cache, tpg):
        for layer, c in zip(self.layers, cache):
            h = layer(h, pos, c, self.rope, tpg)
        return h

    def logits(self, h, tpg):                         # last position only -> [B, V] float32, the same on every rank
        x = rms_norm(h[:, -1], self.norm, self.cfg["rms_norm_eps"])
        return tpg.all_gather((x @ self.lm_head.t()).float(), dim=-1)

    def weight_bytes(self):
        b = sum(l.nbytes for layer in self.layers for l in (layer.q, layer.k, layer.v, layer.o, layer.gate, layer.up, layer.down))
        for name in ("embed", "lm_head"):
            if hasattr(self, name):
                b += getattr(self, name).numel() * 2
        return b
