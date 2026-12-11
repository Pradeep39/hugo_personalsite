# Execute the blog notebooks for real and save their outputs, with videos LINKED instead of embedded.
#
# Runs in the manimcommunity/manim image (the JupyterHub server image) on the cluster:
#   python execute_notebooks.py <published.txt> <notebook.ipynb>...
# Each notebook runs top to bottom in a fresh python3 kernel. Right after the setup cell, an unsaved cell sets
# param = paramQuick, so video scenes render at 480p15: enough to prove every cell runs, and fast on a Pi.
# Every embedded video output (data:video/mp4) is then replaced by a <video> player pointing at the 1080p60
# copy already published on the blog (published.txt maps scene -> file). Stills ($paramStill, -qh as written)
# and printed output stay as executed. The notebook source is not changed; the file is overwritten in place.
#
#   python execute_notebooks.py --relink <published.txt> <notebook.ipynb>...
# rewrites the players of already-executed notebooks (after a change to video_output) without running anything.
#
# The players play only while on screen: preload="none" (nothing downloads until needed) and a small script that
# plays a video when half of it is visible and pauses it when it scrolls away, unless the reader paused it.
# Without the script (e.g. an untrusted notebook in JupyterLab) they are ordinary click-to-play players.
import json
import re
import sys

BASE = "https://minio.pradeepr.cloud/mysite/public/files/"


def url(f):
    """published.txt entries are under static/files/linalg/ unless they name their own folder (private-cloud/...)."""
    return BASE + (f if "/" in f else "linalg/" + f)

PLAY_IN_VIEW = """<script>
(function () {
  // every player carries this script; they share one observer, and each copy attaches it to players not yet observed
  if (!("IntersectionObserver" in window)) return;
  var io = window.__playInView = window.__playInView || new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      var v = e.target;
      if (e.isIntersecting) {
        if (!v.dataset.userPaused) { var p = v.play(); if (p && p.catch) p.catch(function () {}); }
      } else if (!v.paused) {
        v.dataset.autoPausing = "1"; v.pause();
      }
    });
  }, {threshold: 0.5});
  function attach() {
    document.querySelectorAll("video[data-play-in-view]:not([data-observed])").forEach(function (v) {
      v.dataset.observed = "1";
      v.addEventListener("pause", function () {
        if (v.dataset.autoPausing) delete v.dataset.autoPausing; else v.dataset.userPaused = "1";
      });
      v.addEventListener("play", function () { delete v.dataset.userPaused; });
      io.observe(v);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", attach); else attach();
})();
</script>"""


def video_html(url, scene):
    return (f'<video src="{url}" data-play-in-view controls loop muted playsinline preload="none" style="max-width: 100%;"></video>'
            f'<p style="font-size: 0.85em; opacity: 0.7;">{scene}: the 1080p60 render published on '
            f'<a href="https://pradeepr.cloud">pradeepr.cloud</a> (run the cell to render it yourself)</p>'
            + PLAY_IN_VIEW)


def video_output(url, scene):
    import nbformat
    return nbformat.v4.new_output("display_data", data={"text/html": video_html(url, scene), "text/plain": f"<video {url}>"})


def manim_cells(nb):
    for cell in nb.cells:
        if cell.cell_type == "code":
            m = re.match(r"%%manim\s+\$(\w+)\s+(\w+)", cell.source)
            if m and m.group(1) != "paramStill":
                yield cell, m.group(2)


def main(argv):
    import nbformat
    relink = argv[:1] == ["--relink"]
    if relink:
        argv = argv[1:]
    published = {}
    for line in open(argv[0]):
        if line.strip() and not line.startswith("#"):
            scene, f = line.split()
            published[scene] = f

    for path in argv[1:]:
        nb = nbformat.read(path, as_version=4)
        if relink:
            n = 0
            for cell, scene in manim_cells(nb):
                players = [o for o in cell.outputs if f"<video {BASE}" in "".join(o.get("data", {}).get("text/plain", ""))]
                if len(players) != 1:
                    raise SystemExit(f"{path}: {scene}: expected one linked player, found {len(players)}")
                cell.outputs = [video_output(url(published[scene]), scene) if o is players[0] else o for o in cell.outputs]
                n += 1
            nbformat.write(nb, path)
            print(f"{path}: {n} players rewritten", flush=True)
            continue

        from nbclient import NotebookClient
        # the cell that defines the render settings (the first code cell in the post notebooks; later in 6a)
        setup = next((i for i, c in enumerate(nb.cells) if c.cell_type == "code" and "paramQuick =" in c.source), None)
        quick = nbformat.v4.new_code_cell("param = paramQuick  # executor only: draft renders, videos are linked")
        if setup is not None:
            nb.cells.insert(setup + 1, quick)
        NotebookClient(nb, timeout=3600, kernel_name="python3", allow_errors=False,
                       resources={"metadata": {"path": "."}}).execute()
        if quick in nb.cells:
            nb.cells.remove(quick)

        linked = 0
        for cell, scene in manim_cells(nb):
            videos = [o for o in cell.outputs if "data:video/mp4" in json.dumps(o.get("data", {}))]
            if len(videos) != 1:
                raise SystemExit(f"{path}: {scene}: expected one embedded video, found {len(videos)}")
            cell.outputs = [video_output(url(published[scene]), scene) if o is videos[0] else o for o in cell.outputs]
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


if __name__ == "__main__":
    main(sys.argv[1:])
