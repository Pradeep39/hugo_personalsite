"""A client for the endpoint, standard library only: list the models, then stream one chat completion and time it.
  python3 client.py --url http://<host>:8000 [--model <name>] "What is the capital of New Jersey?"
Any OpenAI client works the same way: base URL http://<host>:8000/v1, any API key."""
import argparse
import json
import time
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("prompt", nargs="*", default=["What is the capital of New Jersey? Answer in one sentence."])
ap.add_argument("--url", default="http://localhost:8000")
ap.add_argument("--model", default=None, help="default: the first model the endpoint lists")
ap.add_argument("--max-tokens", type=int, default=64)
a = ap.parse_args()

models = json.load(urllib.request.urlopen(f"{a.url}/v1/models", timeout=30))["data"]
model = a.model or models[0]["id"]
print(f"models: {', '.join(m['id'] for m in models)}")
body = {"model": model, "messages": [{"role": "user", "content": " ".join(a.prompt)}], "max_tokens": a.max_tokens,
        "temperature": 0, "stream": True, "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": False}}          # Qwen3: answer without a thinking block
req = urllib.request.Request(f"{a.url}/v1/chat/completions", json.dumps(body).encode(),
                             {"Content-Type": "application/json"})
t0, first, text, usage = time.time(), None, "", {}
with urllib.request.urlopen(req, timeout=300) as r:
    for raw in r:                                                   # server-sent events: "data: {...}"
        line = raw.decode().strip()
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        ev = json.loads(line[6:])
        for c in ev.get("choices", []):
            delta = c.get("delta", {}).get("content") or ""
            if delta and first is None:
                first = time.time() - t0
            text += delta
        usage = ev.get("usage") or usage
dt = time.time() - t0
n = usage.get("completion_tokens", 0)
print(f"answer: {text.strip()!r}")
print(f"{n} tokens, first after {first * 1000:.0f} ms, {n / dt:.1f} tokens/s, prompt {usage.get('prompt_tokens')} tokens")
