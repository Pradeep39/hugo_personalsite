"""NCCL with several ranks on one GPU (NCCL_MULTI_RANK_GPU_ENABLE=1, NCCL 2.30+): correctness and all-reduce latency.
python nccl_multirank.py <world>   (run.sh starts MPS; LD_PRELOAD picks the newer libnccl)"""
import os, sys, time
import torch, torch.distributed as dist, torch.multiprocessing as mp


def run(rank, world, out):
    os.environ.update(MASTER_ADDR="127.0.0.1", MASTER_PORT="29533",
                      CUDA_MPS_ACTIVE_THREAD_PERCENTAGE=str(100 // world))
    torch.cuda.set_device(0)
    try:
        dist.init_process_group("nccl", rank=rank, world_size=world, device_id=torch.device("cuda:0"))
        x = torch.full((4,), float(rank + 1), device="cuda")
        dist.all_reduce(x)
        ok = x[0].item() == world * (world + 1) / 2
        lat = {}
        for shape in [(1, 5120), (512, 5120)]:
            y = torch.randn(shape, device="cuda", dtype=torch.bfloat16)
            for _ in range(50):
                dist.all_reduce(y)
            torch.cuda.synchronize(); t0 = time.perf_counter()
            for _ in range(500):
                dist.all_reduce(y)
            torch.cuda.synchronize()
            lat[str(shape)] = (time.perf_counter() - t0) / 500 * 1e6
        out.put((rank, ok, lat, torch.cuda.nccl.version()))
        dist.destroy_process_group()
    except Exception as e:
        out.put((rank, False, f"{type(e).__name__}: {str(e).splitlines()[0][:200]}", None))


if __name__ == "__main__":
    world = int(sys.argv[1])
    mp.set_start_method("spawn")
    q = mp.Queue()
    ps = [mp.Process(target=run, args=(r, world, q)) for r in range(world)]
    [p.start() for p in ps]
    for rank, ok, lat, ver in sorted(q.get(timeout=600) for _ in ps):
        print(f"RESULT world {world} rank {rank}: nccl {ver} sum {'ok' if ok else 'WRONG'} all_reduce "
              + (", ".join(f"{k} {v:.0f} us" for k, v in lat.items()) if isinstance(lat, dict) else lat), flush=True)
    [p.join() for p in ps]
