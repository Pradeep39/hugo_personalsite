# Blog notebooks

Jupyter notebooks behind the posts on [pradeepr.cloud](https://pradeepr.cloud). This folder is the source of truth for them:
the notebook service at notebooks.pradeepr.cloud copies them from here into each user's `~/blog-notebooks`.
Hugo ignores this folder, so nothing here is published on the website.

| Notebook | Post |
|---|---|
| `1. Gentle Introduction to Matrices and Linear Algebra.ipynb` | Linear Algebra 1 |
| `2. Solving Systems of Linear Equations.ipynb` | Linear Algebra 2 |
| `3. Higher Dimensional Systems of Linear Equations.ipynb` | Linear Algebra 3 |
| `4. Four Fundamental Subspaces.ipynb` | Linear Algebra 4 |
| `6. Eigenvalues, Eigenvectors and the Singular Value Decomposition.ipynb` | Linear Algebra 6 |
| `6a. Collaborative Filtering with ALS on MovieLens 100K.ipynb` | Linear Algebra 6, collaborative filtering section |

The Manim notebooks (1 to 6) need Manim Community 0.19 with LaTeX and ffmpeg (for example the `manimcommunity/manim`
image). Notebook 6a needs only NumPy and downloads MovieLens 100K from GroupLens on first run (the dataset's license
doesn't allow redistributing it, so it isn't stored here).

`src/` holds the Manim sources the notebooks are built from: `post*.py` (one cell per `# %%` marker) and `common.py`.
`python3 src/build_notebooks.py` regenerates the post notebooks, and `python3 src/run.py <post.py> check|stills|render`
renders scenes outside Jupyter.
