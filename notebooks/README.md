# Blog notebooks

Jupyter notebooks behind the posts on [pradeepr.cloud](https://pradeepr.cloud). This folder is the source of truth for them:
the notebook service at notebooks.pradeepr.cloud copies them from here into each user's `~/blog-notebooks`.
Hugo ignores this folder, so nothing here is published on the website. Read-only views, with no kernel, are at
[nbviewer.pradeepr.cloud](https://nbviewer.pradeepr.cloud).

The notebooks are saved with their outputs, from a real top-to-bottom run (`src/execute_notebooks.py`, in the
`manimcommunity/manim` image). The Manim videos are too big to embed, so each video output is a player for the 1080p60
render published with its post. The run renders them as 480p drafts only to prove every cell runs. Stills and printed
results are the run's own.

| Notebook | Post |
|---|---|
| `1. Gentle Introduction to Matrices and Linear Algebra.ipynb` | Linear Algebra 1 |
| `2. Solving Systems of Linear Equations.ipynb` | Linear Algebra 2 |
| `3. Higher Dimensional Systems of Linear Equations.ipynb` | Linear Algebra 3 |
| `4. Four Fundamental Subspaces.ipynb` | Linear Algebra 4 |
| `6. Eigenvalues, Eigenvectors and the Singular Value Decomposition.ipynb` | Linear Algebra 6 |
| `6a. Collaborative Filtering with ALS on MovieLens 100K.ipynb` | Linear Algebra 6, collaborative filtering section |
| `Private Cloud 6. Post-Quantum Cryptography for the Homelab.ipynb` | Build a Private Cloud, Part 6 (post-quantum ready) |

The Manim notebooks (1 to 6) need Manim Community 0.19 with LaTeX and ffmpeg (for example the `manimcommunity/manim`
image). Notebook 6a needs only NumPy and downloads MovieLens 100K from GroupLens on first run (the dataset's license
doesn't allow redistributing it, so it isn't stored here).

`src/` holds the Manim sources the notebooks are built from: `post*.py`, `pqc_part6.py` (one cell per `# %%` marker) and `common.py`.
`python3 src/build_notebooks.py` regenerates the post notebooks, and `python3 src/run.py <post.py> check|stills|render`
renders scenes outside Jupyter.
