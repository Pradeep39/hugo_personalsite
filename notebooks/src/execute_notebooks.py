# Execute the blog notebooks for real and save their outputs, with videos LINKED instead of embedded.
#
# Runs in the manimcommunity/manim image (the JupyterHub server image) on the cluster:
#   python execute_notebooks.py <published.txt> <notebook.ipynb>...
# Each notebook runs top to bottom in a fresh python3 kernel. Right after the setup cell, an unsaved cell sets
# param = paramQuick, so video scenes render at 480p15: enough to prove every cell runs, and fast on a Pi.
# Every embedded video output (data:video/mp4) is then replaced by a <video> player pointing at the 1080p60
# copy already published on the blog (published.txt maps scene -> file); it autoplays, muted and looping.
# Stills ($paramStill, -qh as written) and printed output stay as executed. The notebook source is not changed; the file is overwritten in place.
import json
import re
import sys

import nbformat
from nbclient import NotebookClient

BASE = "https://minio.pradeepr.cloud/mysite/public/files/linalg/"
published = {}
for line in open(sys.argv[1]):
    if line.strip() and not line.startswith("#"):
        scene, f = line.split()
        published[scene] = f


def video_output(url, scene):
    html = (f'<video src="{url}" controls autoplay loop muted playsinline preload="metadata" style="max-width: 100%;"></video>'
            f'<p style="font-size: 0.85em; opacity: 0.7;">{scene}: the 1080p60 render published on '
            f'<a href="https://pradeepr.cloud">pradeepr.cloud</a> (run the cell to render it yourself)</p>')
    return nbformat.v4.new_output("display_data", data={"text/html": html, "text/plain": f"<video {url}>"})


for path in sys.argv[2:]:
    nb = nbformat.read(path, as_version=4)
    setup = next(i for i, c in enumerate(nb.cells) if c.cell_type == "code")
    quick = nbformat.v4.new_code_cell("param = paramQuick  # executor only: draft renders, videos are linked")
    if "paramQuick" in nb.cells[setup].source:
        nb.cells.insert(setup + 1, quick)
    NotebookClient(nb, timeout=3600, kernel_name="python3", allow_errors=False,
                   resources={"metadata": {"path": "."}}).execute()
    if quick in nb.cells:
        nb.cells.remove(quick)

    linked = 0
    for cell in nb.cells:
        if cell.cell_type != "code":
            continue
        m = re.match(r"%%manim\s+\$(\w+)\s+(\w+)", cell.source)
        if not m:
            continue
        kind, scene = m.groups()
        videos = [o for o in cell.outputs if "data:video/mp4" in json.dumps(o.get("data", {}))]
        if kind == "paramStill":
            continue
        if len(videos) != 1:
            raise SystemExit(f"{path}: {scene}: expected one embedded video, found {len(videos)}")
        cell.outputs = [video_output(BASE + published[scene], scene) if o is videos[0] else o for o in cell.outputs]
        linked += 1
    # the executor's own cell is gone, so renumber execution counts to stay sequential
    n = 0
    for cell in nb.cells:
        if cell.cell_type == "code" and cell.get("execution_count") is not None:
            n += 1
            cell.execution_count = n
            for o in cell.outputs:
                if "execution_count" in o:
                    o["execution_count"] = n
    nbformat.write(nb, path)
    print(f"{path}: executed, {linked} videos linked", flush=True)
