#!/usr/bin/env python3
"""Build one Jupyter notebook per post from the src/post*.py cell files.

  python3 build_notebooks.py            # writes ../<Post title>.ipynb for every post

Cells: a title, the shared setup (common.py), helper cells, and one `%%manim $param Scene` cell per
animation (`$paramStill` for stills), the same magic style as the original manim.ipynb.
"""
import os
import re
import sys

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import cells  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, ".."))

POSTS = {
    "post1_matrices.py": "1. Gentle Introduction to Matrices and Linear Algebra",
    "post2_systems_of_equations.py": "2. Solving Systems of Linear Equations",
    "post3_higher_dimensions.py": "3. Higher Dimensional Systems of Linear Equations",
    "post4_four_subspaces.py": "4. Four Fundamental Subspaces",
    "post6_eigen_svd.py": "6. Eigenvalues, Eigenvectors and the Singular Value Decomposition",
    "pqc_part6.py": "Private Cloud 6. Post-Quantum Cryptography for the Homelab",
    "lakehouse_part8.py": "Private Cloud 8. Spark and Trino Share One Kueue Cohort",
}

# Where each scene is used on pradeepr.cloud: file names under static/files/linalg/, or folder/file for other series.
PUBLISHED = {}
for line in open(os.path.join(HERE, "published.txt")):
    if line.strip() and not line.startswith("#"):
        scene, file_ = line.split()
        PUBLISHED[scene] = file_


def md_from_comments(code):
    return "\n".join(re.sub(r"^# ?", "", l) for l in code.splitlines())


def build(src, title):
    nb = new_notebook()
    nb.metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
    }
    parts = cells(os.path.join(HERE, src))
    body = []
    scenes = []
    for kind, name, code in parts:
        if kind == "markdown":
            body.append(new_markdown_cell(md_from_comments(code)))
        elif kind == "helper":
            body.append(new_code_cell(code.rstrip()))
        else:
            magic = "$paramStill" if kind == "still" else "$param"
            doc = re.search(r'"""(.*?)"""', code, re.S)
            note = doc.group(1).strip().split("\n")[0] if doc else ""
            used = PUBLISHED.get(name)
            md = f"### `{name}`" + (f"  \n{note}" if note else "")
            if used:
                md += f"  \n*On the blog as* `static/files/{used if '/' in used else 'linalg/' + used}`"
            body.append(new_markdown_cell(md))
            body.append(new_code_cell(f"%%manim {magic} {name}\n" + code.rstrip()))
            scenes.append(name)
    intro = [
        body.pop(0) if body and body[0].cell_type == "markdown" else new_markdown_cell(f"# {title}"),
        new_markdown_cell(
            "Run the setup cell first, then any scene cell. `$param` renders a 1080p60 movie like the ones on the blog, "
            "`$paramStill` the last frame as a PNG, and `$paramQuick` a fast 480p draft. "
            "Requires `pip install manim` and a LaTeX install (MathTex)."
        ),
        new_code_cell(open(os.path.join(HERE, "common.py")).read().rstrip()),
    ]
    nb.cells = intro + body
    path = os.path.join(OUT, f"{title}.ipynb")
    nbformat.write(nb, path)
    return path, scenes


if __name__ == "__main__":
    for src, title in POSTS.items():
        path, scenes = build(src, title)
        nbformat.validate(nbformat.read(path, as_version=4))
        print(f"{os.path.basename(path)}: {len(scenes)} scenes")
