"""The results table from run-all.sh's logs: decode speed per layout and mode, weights per process, and how many of
the generated tokens match the unsplit run's. python3 summarize.py results"""
import ast
import os
import re
import sys

d = sys.argv[1] if len(sys.argv) > 1 else "results"


def read(name):
    p = os.path.join(d, name)
    if not os.path.exists(p):
        return None
    t = open(p).read()
    m = re.search(r"decode ([\d.]+) tokens/s", t)
    w = [float(x) for x in re.findall(r"weights ([\d.]+) GB", t)]
    ids = [ast.literal_eval(l.split("RESULT ids ", 1)[1]) for l in t.splitlines() if l.startswith("RESULT ids")]
    return dict(speed=float(m.group(1)) if m else None, weights=w, ids=ids)


def agree(ids, ref):
    if not ids or not ref:
        return "?"
    firsts = [next((j for j, (a, b) in enumerate(zip(r, g)) if a != b), None) for r, g in zip(ref, ids)]
    same = sum(f is None for f in firsts)
    return f"{same}/{len(firsts)} identical" + ("" if same == len(firsts) else
                                                 " (first difference at token " + ", ".join(str(f) for f in firsts if f is not None) + ")")


layouts = sorted({f.split("-")[0] for f in os.listdir(d) if f.endswith(".log")},
                 key=lambda l: (int(l.split("x")[0]) * int(l.split("x")[1]), l))
print("| Layout | Processes | Weights per process | Micro-batches (tokens/s) | Batched (tokens/s) | Answers vs unsplit |")
print("|---|---|---|---|---|---|")
ref = {m: (read(f"1x1-{m}.log") or {}).get("ids") for m in ("micro", "batched")}
for l in layouts:
    tp, pp = map(int, l.split("x"))
    mi, ba = read(f"{l}-micro.log"), read(f"{l}-batched.log")
    w = (mi or ba or {}).get("weights") or [0]
    weights = f"{min(w):.2f} GB" if min(w) == max(w) else f"{min(w):.2f}-{max(w):.2f} GB"
    sp = lambda r: f"{r['speed']:.1f}" if r and r["speed"] else "-"
    ag = "reference" if l == "1x1" else "; ".join(f"{m}: {agree(r['ids'], ref[m])}" for m, r in (("micro", mi), ("batched", ba)) if r)
    print(f"| TP={tp} x PP={pp} | {tp * pp} | {weights} | {sp(mi)} | {sp(ba)} | {ag} |")
