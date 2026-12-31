"""Collectives between the shards over NCCL, with several ranks on one GPU.

NCCL 2.30 and later let ranks share a GPU with NCCL_MULTI_RANK_GPU_ENABLE=1 (experimental; NCCL's defaults are
tuned for about two ranks per GPU, and NCCL_MAX_CTAS limits each rank's channels). PyTorch 2.11 ships NCCL 2.28,
so run.sh preloads a newer libnccl.so.2 (NCCL_LIB) in its place.

One process group for all ranks, plus one NCCL communicator per group of the layout (plan_groups): each stage's
tensor-parallel ranks, each pipeline hand-off pair, and the hand-back pairs from the last stage to the first.
"""
import torch
import torch.distributed as dist


def plan_groups(tp, pp):
    """The groups of a TP x PP layout. Rank = stage * tp + t. Returns {name: [ranks]}."""
    groups = {}
    for s in range(pp):
        groups[f"tp{s}"] = [s * tp + t for t in range(tp)]
    for s in range(pp - 1):                                  # stage s -> s+1, one pair per TP index
        for t in range(tp):
            groups[f"pp{s}.{t}"] = [s * tp + t, (s + 1) * tp + t]
    if pp > 1:                                               # the last stage hands the sampled tokens back
        for t in range(tp):
            groups[f"back.{t}"] = [(pp - 1) * tp + t, t]
    return groups


class Group:
    def __init__(self, name, ranks, me, pg):
        self.name, self.ranks, self.me, self.pg = name, list(ranks), me, pg
        self.n = len(self.ranks)
        self.ops = 0

    def all_reduce(self, x):
        """Sum of x over the group."""
        if self.n == 1:
            return x
        out = x.contiguous().clone()
        dist.all_reduce(out, group=self.pg)
        self.ops += 1
        return out

    def all_gather(self, x, dim=-1):
        """The members' x concatenated along dim, in rank order."""
        if self.n == 1:
            return x
        x = x.contiguous()
        buf = torch.empty((self.n,) + tuple(x.shape), dtype=x.dtype, device=x.device)
        dist.all_gather_into_tensor(buf, x, group=self.pg)
        self.ops += 1
        return torch.cat(list(buf.unbind(0)), dim=dim)

    def send(self, x):
        """Point-to-point, in a two-member group: the other member calls recv."""
        dist.send(x.contiguous(), dst=self.ranks[1 - self.ranks.index(self.me)], group=self.pg)
        self.ops += 1

    def recv(self, shape, dtype):
        out = torch.empty(shape, dtype=dtype, device="cuda")
        dist.recv(out, src=self.ranks[1 - self.ranks.index(self.me)], group=self.pg)
        self.ops += 1
        return out


def connect(me, world, groups, port=29540):
    """In each rank: join the process group, then create every group's communicator (all ranks create all groups,
    in the same order, as torch.distributed requires) and return {name: Group} for the groups I am in."""
    # No device_id: communicators are created lazily, on a group's first operation, so the all-ranks group (never
    # used for a collective here) costs no GPU memory. Every NCCL communicator allocates channels and buffers on the
    # GPU, and with 16 ranks on one GPU they add up: NCCL_MAX_CTAS / NCCL_BUFFSIZE cap them (run-all.sh does for 4x4).
    dist.init_process_group("nccl", init_method=f"tcp://127.0.0.1:{port}", rank=me, world_size=world)
    mine = {}
    for name, ranks in groups.items():
        pg = dist.new_group(ranks)
        if me in ranks:
            mine[name] = Group(name, ranks, me, pg)
    return mine
