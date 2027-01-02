"""A client for the endpoint: health, model info, then a streamed generation, turned back into text.

vLLM's gRPC service (vllm.grpc.engine.VllmEngine) takes text or token ids and streams token ids back: the client
applies the model's chat template and decodes with the model's own tokenizer (transformers, from the same model id).

  python3 client.py --target <host>:50051 --model Qwen/Qwen3-14B-AWQ "What is the capital of New Jersey?"
"""
import argparse
import time
import uuid

import grpc
from grpc_health.v1 import health_pb2, health_pb2_grpc
from smg_grpc_proto import vllm_engine_pb2 as pb, vllm_engine_pb2_grpc as pbg

ap = argparse.ArgumentParser()
ap.add_argument("prompt", nargs="*", default=["What is the capital of New Jersey? Answer in one sentence."])
ap.add_argument("--target", default="localhost:50051")
ap.add_argument("--model", required=True, help="the served model's id or path, for its tokenizer")
ap.add_argument("--max-tokens", type=int, default=64)
ap.add_argument("--wait", type=float, default=0, help="seconds to wait for the server to report SERVING")
a = ap.parse_args()

ch = grpc.insecure_channel(a.target)
health = health_pb2_grpc.HealthStub(ch)
t0 = time.time()
while True:                                          # the standard gRPC health check, as Kubernetes probes it
    try:
        st = health.Check(health_pb2.HealthCheckRequest(service=""), timeout=5).status
        if st == health_pb2.HealthCheckResponse.SERVING:
            break
    except grpc.RpcError:
        pass
    if time.time() - t0 > a.wait:
        raise SystemExit(f"{a.target} is not SERVING")
    time.sleep(5)

stub = pbg.VllmEngineStub(ch)
info = stub.GetModelInfo(pb.GetModelInfoRequest(), timeout=30)
print(f"model {info.served_model_name or info.model_path}: context {info.max_context_length}, "
      f"vocab {info.vocab_size}, {', '.join(info.architectures)}")

from transformers import AutoTokenizer                # noqa: E402

tok = AutoTokenizer.from_pretrained(a.model)
text = tok.apply_chat_template([{"role": "user", "content": " ".join(a.prompt)}], tokenize=False,
                               add_generation_prompt=True, enable_thinking=False)
ids = tok(text, add_special_tokens=False)["input_ids"]
req = pb.GenerateRequest(request_id=str(uuid.uuid4()), tokenized=pb.TokenizedInput(original_text=text, input_ids=ids),
                         sampling_params=pb.SamplingParams(temperature=0.0, max_tokens=a.max_tokens), stream=True)
out, t0, first = [], time.time(), None
for r in stub.Generate(req, timeout=300):
    if r.HasField("chunk"):
        if first is None:
            first = time.time() - t0
        out += list(r.chunk.token_ids)
    elif r.HasField("complete"):
        done = r.complete
dt = time.time() - t0
print(f"answer: {tok.decode(out, skip_special_tokens=True).strip()!r}")
print(f"{len(out)} tokens, first after {first * 1000:.0f} ms, {len(out) / dt:.1f} tokens/s, "
      f"finish reason {done.finish_reason}, prompt {done.prompt_tokens} tokens")
