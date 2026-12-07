#!/usr/bin/env python3
"""Test / render the blog animation sources outside Jupyter.

  python3 run.py <post.py> check            # dry-run every scene (fast, catches errors)
  python3 run.py <post.py> stills [-qm]     # render the last frame of each scene to PNG
  python3 run.py <post.py> render [Scene…]  # render movies (1080p60) / stills for 'still' cells

The module it builds is exactly what the notebook runs: common.py, then each code cell in order.
"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def cells(path):
    """[(kind, name, code)] where kind is markdown | helper | scene | still."""
    out, cur = [], None
    for line in open(path):
        m = re.match(r"# %% (\[markdown\]|helper|scene|still)\s*(\w*)", line)
        if m:
            if cur:
                out.append(cur)
            kind = "markdown" if m.group(1) == "[markdown]" else m.group(1)
            cur = [kind, m.group(2), []]
            continue
        if cur is None:
            continue
        cur[2].append(line)
    if cur:
        out.append(cur)
    return [(k, n, "".join(c).strip("\n") + "\n") for k, n, c in out]


def module_for(path, out_dir):
    code = open(os.path.join(HERE, "common.py")).read() + "\n\n"
    for kind, name, c in cells(path):
        if kind != "markdown":
            code += c + "\n\n"
    os.makedirs(out_dir, exist_ok=True)
    mod = os.path.join(out_dir, os.path.basename(path))
    open(mod, "w").write(code)
    return mod


def main():
    path, action = sys.argv[1], sys.argv[2]
    extra = sys.argv[3:]
    work = os.path.join(HERE, "..", "build", os.path.splitext(os.path.basename(path))[0])
    mod = module_for(os.path.abspath(path), work)
    scenes = [(k, n) for k, n, _ in cells(path) if k in ("scene", "still")]
    wanted = [a for a in extra if not a.startswith("-")]
    flags = [a for a in extra if a.startswith("-")]
    if wanted:
        scenes = [s for s in scenes if s[1] in wanted]
    if action == "check":
        sys.path.insert(0, work)
        os.chdir(work)  # Manim writes its Tex cache under ./media
        os.makedirs(os.path.join(work, 'media', 'Tex'), exist_ok=True)  # dry runs don't create it
        from manim import tempconfig
        import importlib
        with tempconfig({"quality": "low_quality", "disable_caching": True, "write_to_movie": False,
                         "verbosity": "ERROR", "dry_run": True, "progress_bar": "none"}):
            m = importlib.import_module(os.path.splitext(os.path.basename(mod))[0])
            bad = 0
            for kind, name in scenes:
                t0 = time.time()
                try:
                    getattr(m, name)().render()
                    print(f"OK   {name} ({time.time() - t0:.0f}s)", flush=True)
                except Exception as e:  # noqa: BLE001
                    bad += 1
                    print(f"FAIL {name}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            sys.exit(1 if bad else 0)
    q = next((f for f in flags if f in ("-ql", "-qm", "-qh")), "-qh")
    for kind, name in scenes:
        args = ["manim", "-v", "ERROR", "--progress_bar", "none", "--disable_caching", q]
        if action == "stills" or kind == "still":
            args.append("-s")
        t0 = time.time()
        r = subprocess.run(args + [mod, name], cwd=work, capture_output=True, text=True)
        status = "OK  " if r.returncode == 0 else "FAIL"
        print(f"{status} {name} ({time.time() - t0:.0f}s)", flush=True)
        if r.returncode:
            print((r.stdout + r.stderr)[-1500:])


if __name__ == "__main__":
    main()
