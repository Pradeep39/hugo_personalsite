---
title: "6. Eigenvalues, Eigenvectors and the Singular Value Decomposition"
date: 2026-11-25
description: 6. Eigenvalues, Eigenvectors and the Singular Value Decomposition
draft: true
menu:
  sidebar:
    name: 6. Eigenvalues, Eigenvectors and SVD
    identifier: eigen-svd
    parent: linalg
    weight: 14
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---
### A short history of "own" vectors

The word *eigen* is German for "own" or "characteristic". The idea is older than the word: in the 1750s Euler and Lagrange, studying how rigid bodies spin, discovered that every body has special *principal axes* about which it rotates without wobbling. Cauchy turned this into algebra in 1829 with the characteristic equation, and in 1904 David Hilbert gave the objects their modern names: eigenvalues and eigenvectors. Their more general cousin, the Singular Value Decomposition, was discovered independently by Eugenio Beltrami (1873) and Camille Jordan (1874), and it became the workhorse of numerical computing after Gene Golub and William Kahan found a stable way to compute it in 1965. Today it sits underneath principal component analysis, recommender systems, image compression and the low-rank adapters used to fine-tune large language models.

In the first post of this series we saw a matrix as a transformation of space. In this post we ask a simple question about that transformation, *which directions does it leave alone?*, and follow the answer all the way to a decomposition that works for every matrix.

<p><a href="/mysite/public/files/linalg/eigen-svd/index.html" target="_blank" rel="noopener"><b>▶ Open the interactive companion</b></a> to try every idea in this post as a hands-on, draggable demo.</p>

### Eigenvectors: the directions that stay on their line

When a matrix transforms the plane, most vectors get knocked off the line they started on. An **eigenvector** is a non-zero vector that only gets stretched or flipped, so it stays on its own line through the origin. The amount it is stretched by is its **eigenvalue** $\lambda$:

$$A\vec{v} = \lambda\vec{v}$$

Take the matrix from our first post. Watch the yellow and purple vectors: they stay on their dashed lines, one tripled and one unchanged, while the blue vector $\vec{w}$ is turned off its line.

$$A = \begin{bmatrix} 2 & 1 \\\\ 1 & 2 \end{bmatrix}, \quad A\begin{bmatrix} 1 \\\\ 1 \end{bmatrix} = 3\begin{bmatrix} 1 \\\\ 1 \end{bmatrix}, \quad A\begin{bmatrix} 1 \\\\ -1 \end{bmatrix} = 1\begin{bmatrix} 1 \\\\ -1 \end{bmatrix}$$

<video src='/mysite/public/files/linalg/EIG_StayOnTheirLine.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Finding eigenvalues: the characteristic equation

Rewrite $A\vec{v} = \lambda\vec{v}$ as $(A - \lambda I)\vec{v} = \vec{0}$. A non-zero $\vec{v}$ can only be sent to the zero vector if $A - \lambda I$ collapses space, which happens exactly when its determinant is zero:

$$\det(A - \lambda I) = \det\begin{bmatrix} 2-\lambda & 1 \\\\ 1 & 2-\lambda \end{bmatrix} = (2-\lambda)^2 - 1 = 0$$

$$\lambda^2 - 4\lambda + 3 = 0 \quad\Longrightarrow\quad \lambda_1 = 3,\ \lambda_2 = 1$$

For any 2×2 matrix the characteristic equation is $\lambda^2 - (\text{trace}\,A)\,\lambda + \det A = 0$, which gives two lovely facts: the eigenvalues **add up to the trace** ($3 + 1 = 2 + 2$) and **multiply to the determinant** ($3 \times 1 = 2\cdot 2 - 1\cdot 1$). Plugging each $\lambda$ back into $(A - \lambda I)\vec{v} = \vec{0}$ gives its eigenvector, $(1, 1)$ for $\lambda = 3$ and $(1, -1)$ for $\lambda = 1$.

Not every matrix cooperates. A rotation turns *every* direction, so it has no real eigenvectors (its eigenvalues are complex), and a shear such as $\begin{bmatrix} 1 & 1 \\\\ 0 & 1 \end{bmatrix}$ has only one eigen-direction.

### Diagonalization: change basis, stretch, change back

When a matrix has a full set of eigenvectors, they make the perfect coordinate system for it. A full set means enough independent eigenvectors, pointing in genuinely different directions, to serve as the axes of a coordinate system: two for a 2×2 matrix, $n$ for an $n \times n$ one. Our $A$ qualifies with $(1, 1)$ and $(-1, 1)$, but the shear above doesn't: its only eigenvector line is $(1, 0)$, and one line can't span the plane. Put the eigenvectors in the columns of $P$ and the eigenvalues on the diagonal of $\Lambda$ (capital lambda):

$$A = P\,\Lambda\,P^{-1}, \quad P = \frac{1}{\sqrt{2}}\begin{bmatrix} 1 & -1 \\\\ 1 & 1 \end{bmatrix}, \quad \Lambda = \begin{bmatrix} 3 & 0 \\\\ 0 & 1 \end{bmatrix}$$

Read it right to left: $P^{-1}$ re-expresses everything in eigen-coordinates (the eigenvectors land on the axes), $\Lambda$ simply stretches each axis by its eigenvalue, and $P$ takes us back. A transformation that shears the grid is secretly just two stretches viewed in the right coordinates. Here I write the second eigenvector as $(-1, 1)$, the same line as $(1, -1)$ pointing the other way, so that $P$ is a pure 45° rotation and $P^{-1}$ is simply the rotation back. In the animation below, $A$ first acts on its own and leaves a dashed outline, then the three steps rebuild the same move and land exactly on that outline.

<video src='/mysite/public/files/linalg/EIG_Diagonalization.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Diagonalization makes powers trivial: $A^n = P\,\Lambda^n P^{-1}$, and $\Lambda^n$ just raises each eigenvalue to the $n$-th power. That is why repeatedly applying a matrix pulls every vector towards the eigenvector with the largest $|\lambda|$, because the component along it grows fastest. For our $A$, every application triples the $\vec{v}_1$ part of a vector and leaves the $\vec{v}_2$ part as is, so after $k$ steps the $\vec{v}_1$ part is $3^k$ times bigger. The vector also keeps getting longer, so we rescale it to length 1 after every step; only its direction matters, which is what $\frac{A^k\vec{x}}{\lVert A^k\vec{x}\rVert} \to \vec{v}_1$ says. The double bars denote the **norm**, the ordinary (Euclidean) length of a vector: $\lVert (a, b) \rVert = \sqrt{a^2 + b^2}$, so dividing a vector by its norm keeps its direction and makes its length exactly 1. This **power method** is how Google's original PageRank found the most important pages on the web.

<video src='/mysite/public/files/linalg/EIG_PowerIteration.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Where eigenvectors fall short

Eigen-decomposition is powerful but limited: rotations have no real eigenvectors, shears don't have enough of them, eigenvectors are generally not perpendicular (so eigen-coordinates are skewed), and for a non-square matrix (say 1000 users by 50 movies) $A\vec{v} = \lambda\vec{v}$ doesn't even make sense because input and output live in different spaces. We want a decomposition that **always exists**, uses **perpendicular** directions and works for **any shape**. The trick is to change the question from *"which directions don't turn?"* to *"which perpendicular directions stay perpendicular?"*

### The Singular Value Decomposition

Every matrix turns the unit circle into an ellipse. An ellipse has two perpendicular axes, and here is the key fact: there is always a pair of perpendicular unit vectors $\vec{v}_1, \vec{v}_2$ that the matrix sends exactly onto those axes,

$$A\vec{v}_1 = \sigma_1\vec{u}_1, \qquad A\vec{v}_2 = \sigma_2\vec{u}_2, \qquad \vec{v}_1 \perp \vec{v}_2,\ \ \vec{u}_1 \perp \vec{u}_2$$

The lengths $\sigma_1 \ge \sigma_2 \ge 0$ are the **singular values**: the most and the least the matrix stretches any unit vector. Here is the non-symmetric matrix $A = \begin{bmatrix} 1.5 & 1.2 \\\\ 0.2 & 0.8 \end{bmatrix}$ with $\sigma_1 = 2.04$ and $\sigma_2 = 0.47$:

<video src='/mysite/public/files/linalg/SVD_CircleToEllipse.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Collecting the $\vec{v}$'s into $V$, the $\vec{u}$'s into $U$ and the $\sigma$'s into $\Sigma$ gives the decomposition:

$$A = U\,\Sigma\,V^{\mathsf T}$$

It has the same "change coordinates, stretch, change back" shape as $P\Lambda P^{-1}$, but now both coordinate changes are **pure rotations** (no skewing), the input and output get **their own** rotations, and it exists for **every** matrix, including rotations, shears and rectangular matrices. Any linear transformation is a rotation, a stretch along the axes, and another rotation:

<video src='/mysite/public/files/linalg/SVD_RotateStretchRotate.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Computing the SVD from an eigenproblem

How do we find $V$ and $\Sigma$? Look at $A^{\mathsf T}A$:

$$A^{\mathsf T}A = V\Sigma^{\mathsf T}U^{\mathsf T}\,U\Sigma V^{\mathsf T} = V\,\Sigma^2\,V^{\mathsf T}$$

since $U^{\mathsf T}U = I$ for a rotation. That is an eigen-decomposition! The right singular vectors are the **eigenvectors of $A^{\mathsf T}A$** and the singular values are the **square roots of its eigenvalues**. Because $A^{\mathsf T}A$ is symmetric, its eigenvectors are always real and perpendicular, which are exactly the guarantees plain eigen-decomposition was missing. For our example:

$$A^{\mathsf T}A = \begin{bmatrix} 2.29 & 1.96 \\\\ 1.96 & 2.08 \end{bmatrix}, \quad \lambda = 4.15,\ 0.22 \quad\Longrightarrow\quad \sigma = \sqrt{4.15},\ \sqrt{0.22} = 2.04,\ 0.47$$

The SVD also completes the story from the last post: the pseudoinverse we used for least squares is simply $A^{+} = V\,\Sigma^{+}U^{\mathsf T}$, where $\Sigma^{+}$ inverts the non-zero singular values.

### Low-rank approximation: keep the big stretches

For a large matrix the SVD is a sum of simple rank-one layers, ordered by importance:

$$A = \sigma_1\vec{u}_1\vec{v}_1^{\mathsf T} + \sigma_2\vec{u}_2\vec{v}_2^{\mathsf T} + \sigma_3\vec{u}_3\vec{v}_3^{\mathsf T} + \dots$$

Singular values usually fall off quickly, so the first few layers carry most of the information. Keeping only the first $k$ gives the **best possible** rank-$k$ approximation of $A$ (the theorem of Eckart and Young, 1936). Treating the photo of the Raspberry Pi 5 from the private cloud series as a matrix of pixel brightnesses, a handful of layers already shows the board, and 80 layers keep 99.8% of the energy:

<video src='/mysite/public/files/linalg/SVD_LowRankApproximation.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

This one idea is image compression, noise removal, recommendation systems (a user × movie matrix is approximately low rank) and principal component analysis. It is also why LoRA can fine-tune a large language model by learning only a low-rank update to its weight matrices.

### Try it yourself

The interactive companion lets you drag vectors to hunt for eigenvectors, step through $P\Lambda P^{-1}$ and $U\Sigma V^{\mathsf T}$ for any 2×2 matrix, watch the power method converge, and compress (or draw) an image with a rank slider.

<iframe src="/mysite/public/files/linalg/eigen-svd/index.html" width="100%" height="900" style="border:0;border-radius:10px" loading="lazy" title="Interactive eigenvectors and SVD tutorial"></iframe>

### Conclusion

Eigenvectors find the directions a square matrix leaves on their own line, and eigenvalues tell us how much they stretch. When there are enough of them, the matrix is just a set of stretches in the right coordinates, which makes its powers and long-run behaviour easy to understand. The Singular Value Decomposition removes every restriction: for any matrix it finds perpendicular directions that map to perpendicular directions, ranks them by how much they matter, and lets us keep only what matters most. Rotate, stretch, rotate: that is the geometry behind PCA, recommender systems and the low-rank tricks of modern AI.
