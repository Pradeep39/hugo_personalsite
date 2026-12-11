#!/usr/bin/env python3
"""Collect rendered scenes into ../out/ under their blog file names (see published.txt).

Movies are re-encoded (H.264, CRF 26, faststart, no audio) at the same 1920x1080@60 — the blog's
existing videos use the same format. Stills are copied as PNG.
"""
import glob
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "..", "build")
OUT = os.path.join(HERE, "..", "out")
os.makedirs(OUT, exist_ok=True)

published = {}
for line in open(os.path.join(HERE, "published.txt")):
    if line.strip() and not line.startswith("#"):
        scene, f = line.split()
        published[scene] = f

# scene -> source file, so renders older than their source are rejected as stale
import re as _re
src_of = {}
for f in glob.glob(os.path.join(HERE, "post*.py")) + glob.glob(os.path.join(HERE, "pqc*.py")):
    for m in _re.finditer(r"# %% (?:scene|still) (\w+)", open(f).read()):
        src_of[m.group(1)] = f
newest_common = os.path.getmtime(os.path.join(HERE, "common.py"))

done = 0
stale = []
for scene, target in published.items():
    dst = os.path.join(OUT, target)
    os.makedirs(os.path.dirname(dst), exist_ok=True)            # e.g. out/private-cloud/
    if target.endswith(".png"):
        hits = sorted(glob.glob(os.path.join(BUILD, "*", "media", "images", "*", f"{scene}_ManimCE_*.png")))
        if hits:
            shutil.copyfile(hits[-1], dst)
    else:
        hits = sorted(glob.glob(os.path.join(BUILD, "*", "media", "videos", "*", "1080p60", f"{scene}.mp4")))
        if hits:
            def enc(crf):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", hits[-1], "-c:v", "libx264", "-preset", "slow",
                                "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", dst], check=True)
            enc(26)
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", dst],
                                       capture_output=True, text=True).stdout)
            if os.path.getsize(dst) / dur > 250 * 1024:  # dense moving grids: compress harder (thin lines stay clean)
                enc(31)
    if hits and os.path.getmtime(hits[-1]) < max(os.path.getmtime(src_of[scene]), newest_common):
        stale.append(target)
        os.remove(dst) if os.path.exists(dst) else None
        print(f"{target:34s} STALE (render older than its source) - not collected")
        continue
    if hits:
        done += 1
        print(f"{target:34s} {os.path.getsize(dst) // 1024:6d} KB")
    else:
        print(f"{target:34s} MISSING (scene {scene} not rendered)")
print(f"{done} files in {os.path.abspath(OUT)}" + (f"; {len(stale)} stale" if stale else ""))
