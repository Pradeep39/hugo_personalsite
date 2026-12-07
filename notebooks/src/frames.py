#!/usr/bin/env python3
"""Tile N evenly spaced frames of each video into one image for review: frames.py OUT.png N video…"""
import subprocess, sys
out, n, videos = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
rows = []
for i, v in enumerate(videos):
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v],
                             capture_output=True, text=True).stdout)
    tile = f"/tmp/_frames_{i}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", v, "-vf", f"fps={n}/{d:.3f},scale=480:-1,tile={n}x1",
                    "-frames:v", "1", tile], check=True)
    rows += ["-i", tile]
if len(videos) == 1:
    subprocess.run(["cp", "/tmp/_frames_0.png", out], check=True)
else:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *rows, "-filter_complex", f"vstack={len(videos)}", out], check=True)
print(out)
