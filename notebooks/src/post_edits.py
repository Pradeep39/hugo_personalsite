#!/usr/bin/env python3
"""Point the posts at the v2 animations (for review; nothing is published).

  python3 post_edits.py <posts-dir> <out-dir>

<posts-dir> holds fresh copies of the post folders (…/Linear Algebra/<post>/index.md). Writes the
edited files plus manifest.json to <out-dir>. Only media references change; prose is untouched.
"""
import json
import os
import re
import sys

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
V = "/mysite/public/files/linalg/"


def video(name):
    return f"<video src='{V}{name}' width=100% height=auto controls autoplay muted playsinline loop></video>"


def gif_to_video(s, gif, mp4):
    pat = re.compile(r"!\[[^\]]*\]\(" + re.escape(V + gif) + r"\)")
    assert len(pat.findall(s)) == 1, gif
    return pat.sub(lambda m: video(mp4), s)


def swap(s, old, new):
    assert s.count(V + old) == 1, old
    return s.replace(V + old, V + new)


def before(s, marker, html):
    assert s.count(marker) == 1, marker
    i = s.index(marker)
    line_start = s.rfind("\n", 0, i) + 1
    return s[:line_start] + html + "\n\n" + s[line_start:]


EDITS = {
    "Matrices": lambda s: [
        s := swap(s, "unit_square.png", "unit_square_v2.png"),
        s := gif_to_video(s, "unit_square_4x.gif", "unit_square_4x_v2.mp4"),
        s := gif_to_video(s, "unit_square_3x.gif", "unit_square_3x_v2.mp4"),
        s := swap(s, "determinant_formula.mp4", "determinant_formula_v2.mp4"),
        s := gif_to_video(s, "unit_square_3x_180r.gif", "unit_square_3x_180r_v2.mp4"),
        s := gif_to_video(s, "unit_square_3x_90cr.gif", "unit_square_3x_flipA_v2.mp4"),
        s := gif_to_video(s, "unit_square_3x_90acr.gif", "unit_square_3x_flipB_v2.mp4"),
        s := gif_to_video(s, "unit_cube_to_line.gif", "unit_cube_to_line_v2.mp4"),
        s := gif_to_video(s, "unit_cube_8x.gif", "unit_cube_8x_v2.mp4"),
        s := gif_to_video(s, "unit_cube_4x.gif", "unit_cube_4x_v2.mp4"),
    ][-1],
    "Systems of Equations": lambda s: [
        s := swap(s, "LinearEquationsStep1.png", "LinearEquationsStep1_v2.png"),
        s := swap(s, "System_Equations.mp4", "System_Equations_v2.mp4"),
    ][-1],
    "Systems of Equations in Higher Dimensions": lambda s: [
        s := swap(s, "SOE_plots.mp4", "SOE_plots_v2.mp4"),
        # new Manim views of the four 3D systems, each just above the existing interactive Desmos graph
        s := before(s, "https://www.desmos.com/3D/zwmk3dnrjd", video("SOE_nonsingular_plot_v2.mp4")),
        s := before(s, "https://www.desmos.com/3d/8qxykaowsr", video("SOE_Singular_Rank2_v2.mp4")),
        s := before(s, "https://www.desmos.com/3d/pj9z9wokxo", video("SOE_Singular_Rank1_v2.mp4")),
        s := before(s, "https://www.desmos.com/3d/ihstq8cjsn", video("SOE_Inconsistent_v2.mp4")),
    ][-1],
    "Four Fundamental Subspaces": lambda s: [
        s := swap(s, "SOE_Vectors.mp4", "SOE_Vectors_v2.mp4"),
        s := swap(s, "SOE_Adv_1.mp4", "SOE_Adv_1_v2.mp4"),
        s := gif_to_video(s, "Four_Subspaces.png", "Four_Subspaces_v2.mp4"),  # still image -> the animated version
    ][-1],
}

manifest = []
for post, fn in EDITS.items():
    path = os.path.join(src, post, "index.md")
    s = open(path).read()
    new = fn(s)
    assert new != s
    fname = post.replace(" ", "_") + ".md"
    open(os.path.join(out, fname), "w").write(new)
    manifest.append({"rel": f"content/posts/Math Foundations for AI/Linear Algebra/{post}/index.md", "file": fname})
    print(f"{post}: {len(re.findall(V, s))} → {len(re.findall(V, new))} media references")
json.dump(manifest, open(os.path.join(out, "manifest.json"), "w"), indent=1)
