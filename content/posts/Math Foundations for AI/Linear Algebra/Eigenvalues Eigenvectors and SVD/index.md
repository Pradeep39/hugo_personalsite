---
title: "6. Eigenvalues, Eigenvectors and the Singular Value Decomposition"
date: 2026-11-25
description: "Eigenvalues, eigenvectors and the singular value decomposition: their history, their geometry, and how SVD splits any matrix into rotations and a stretch."
draft: false
menu:
  sidebar:
    name: 6. Eigenvalues, Eigenvectors and SVD
    identifier: eigen-svd
    parent: linalg
    weight: 14
tags: ["Linear Algebra", "Math for AI", "Eigenvalues", "SVD"]
categories: ["Math for AI"]
images: ["hero.png"]
---
### A brief history of eigen-things

The word *eigen* is German for "own" or "characteristic". The idea is older than the word: in the 1750s Euler and Lagrange, studying how rigid bodies spin, discovered that every body has special *principal axes* about which it rotates without wobbling. Cauchy turned this into algebra in 1829 with the characteristic equation, and in 1904 David Hilbert gave the objects their modern names: eigenvalues and eigenvectors. Their more general cousin, the Singular Value Decomposition, was discovered independently by Eugenio Beltrami (1873) and Camille Jordan (1874), and it became the workhorse of numerical computing after Gene Golub and William Kahan found a stable way to compute it in 1965. Today it sits underneath principal component analysis, recommender systems, image compression and the low-rank adapters used to fine-tune large language models.

In the [previous post on least squares]({{< relref "posts/Math Foundations for AI/Linear Algebra/Least Squares Approximation for Linear Regression/index.md" >}}) we met the matrices real data produces: rectangular and far from symmetric, with one row per observation and one column per feature. Multiplying by the transpose made them workable: $A^{\mathsf T}A$ (or $AA^{\mathsf T}$ for a wide matrix) is square and symmetric, and when it is invertible it gives the pseudoinverse. A symmetric matrix mirrors itself across its main diagonal: the entry in row $i$, column $j$ equals the entry in row $j$, column $i$, so it equals its own transpose. $A^{\mathsf T}A$ always has this symmetry, because its $(i, j)$ entry is the dot product of columns $i$ and $j$ of $A$, and a dot product gives the same answer in either order. We ended with the case where it isn't, rank-deficient data, which needs the Singular Value Decomposition.

To get there, we go back to the picture from the first post of this series, a matrix as a transformation of space, and ask a simple question about it: *which directions does it leave alone?* The answer, eigenvectors, is especially well behaved for symmetric matrices like $A^{\mathsf T}A$, and following it leads to a decomposition that works for every matrix, rectangular ones included.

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

For any 2×2 matrix the characteristic equation is $\lambda^2 - (\text{trace}\\,A)\\,\lambda + \det A = 0$, which gives two lovely facts: the eigenvalues **add up to the trace** ($3 + 1 = 2 + 2$) and **multiply to the determinant** ($3 \times 1 = 2\cdot 2 - 1\cdot 1$). Plugging each $\lambda$ back into $(A - \lambda I)\vec{v} = \vec{0}$ gives its eigenvector, $(1, 1)$ for $\lambda = 3$ and $(1, -1)$ for $\lambda = 1$.

Not every matrix cooperates. A rotation turns *every* direction, so it has no real eigenvectors (its eigenvalues are complex), and a shear such as $\begin{bmatrix} 1 & 1 \\\\ 0 & 1 \end{bmatrix}$ has only one eigen-direction. The shear sends $(x, y)$ to $(x + y, y)$: it slides every point sideways by its height, turning the unit square into a parallelogram standing on the $x$-axis. Vectors on the $x$-axis have no height, so they don't move, and $(1, 0)$ is an eigenvector with $\lambda = 1$. Any vector with a non-zero $y$ gets pushed sideways off its line, $(0, 1)$ lands on $(1, 1)$ for example, so $(1, 0)$ (and its multiples) is the only eigenvector the shear has. Its characteristic equation $(1 - \lambda)^2 = 0$ gives $\lambda = 1$ twice, but that repeated eigenvalue still comes with just one eigenvector line.

<img src='/mysite/public/files/linalg/EIG_Shear.png' alt='The shear [[1,1],[0,1]] turns the unit square into a parallelogram on the x-axis; only (1,0) stays on its line' style='width:80%;display:block;margin:0 auto'>

### Diagonalization: change basis, stretch, change back

When a matrix has a full set of eigenvectors, they make the perfect coordinate system for it. A full set means enough independent eigenvectors, pointing in genuinely different directions, to serve as the axes of a coordinate system: two for a 2×2 matrix, $n$ for an $n \times n$ one. Our $A$ qualifies with $(1, 1)$ and $(-1, 1)$, but the shear $\begin{bmatrix} 1 & 1 \\\\ 0 & 1 \end{bmatrix}$ from the previous section doesn't: its only eigenvector line is $(1, 0)$, and one line can't span the plane. Put the eigenvectors in the columns of $P$ and the eigenvalues on the diagonal of $\Lambda$ (capital lambda). An eigenvector can have any length, since any multiple of $(1, 1)$ is still an eigenvector with $\lambda = 3$, so we first scale each one to length 1. Both $(1, 1)$ and $(-1, 1)$ have length $\sqrt{1^2 + 1^2} = \sqrt{2}$, hence the $\frac{1}{\sqrt{2}}$ in every entry of $P$ (and of $P^{-1}$):

$$\underbrace{\begin{bmatrix} 2 & 1 \\\\ 1 & 2 \end{bmatrix}}\_{A} = \underbrace{\begin{bmatrix} \tfrac{1}{\sqrt{2}} & -\tfrac{1}{\sqrt{2}} \\\\ \tfrac{1}{\sqrt{2}} & \tfrac{1}{\sqrt{2}} \end{bmatrix}}\_{P} \cdot \underbrace{\begin{bmatrix} 3 & 0 \\\\ 0 & 1 \end{bmatrix}}\_{\Lambda} \cdot \underbrace{\begin{bmatrix} \tfrac{1}{\sqrt{2}} & \tfrac{1}{\sqrt{2}} \\\\ -\tfrac{1}{\sqrt{2}} & \tfrac{1}{\sqrt{2}} \end{bmatrix}}\_{P^{-1}}$$

Here I write the second eigenvector as $(-1, 1)$, the same line as $(1, -1)$ pointing the other way, so that $P$ is a pure 45° rotation. Unit-length, perpendicular columns are what make it a rotation: without the $\frac{1}{\sqrt{2}}$, $P$ would also stretch everything by $\sqrt{2}$, so its inverse would have to shrink by $\frac{1}{\sqrt{2}}$ on top of rotating back: $\frac{1}{2}\begin{bmatrix} 1 & 1 \\\\ -1 & 1 \end{bmatrix}$ instead of $P^{\mathsf T}$ (the factorization still holds, it is just less clean). Undoing a rotation is just rotating back, and for a rotation that is the same as flipping the matrix over its diagonal, so $P^{-1} = P^{\mathsf T}$, a 45° turn clockwise. Multiply the three matrices on the right and you get $A$ back.

Why read it right to left? A matrix acts on the vector to its right, so in $A\vec{x} = P\\,\Lambda\\,P^{-1}\vec{x}$ the matrix next to $\vec{x}$ goes first: $A\vec{x} = P\big(\Lambda\\,(P^{-1}\vec{x})\big)$, just like $f(g(x))$ applies $g$ before $f$. So $P^{-1}$ acts first and re-expresses everything in eigen-coordinates (the eigenvectors land on the axes; for example $P^{-1}$ sends the eigenvector $(1, 1)/\sqrt{2}$ to $(1, 0)$), then $\Lambda$ simply stretches each axis by its eigenvalue, and $P$ takes us back. A transformation that skews the grid is secretly just two stretches viewed in the right coordinates. In the animation below, $A$ first acts on its own and leaves a dashed outline, then the three steps rebuild the same move and land exactly on that outline.

<video src='/mysite/public/files/linalg/EIG_Diagonalization.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Diagonalization makes powers trivial: $A^n = P\\,\Lambda^n P^{-1}$, and $\Lambda^n$ just raises each eigenvalue to the $n$-th power. That is why repeatedly applying a matrix pulls every vector towards the eigenvector with the largest $|\lambda|$, because the component along it grows fastest. For our $A$, every application triples the $\vec{v}_1$ part of a vector and leaves the $\vec{v}_2$ part as is, so after $k$ steps the $\vec{v}_1$ part is $3^k$ times bigger. The vector also keeps getting longer, so we rescale it to length 1 after every step; only its direction matters, which is what $\frac{A^k\vec{x}}{\lVert A^k\vec{x}\rVert} \to \vec{v}_1$ says. The double bars denote the **norm**, the ordinary (Euclidean) length of a vector: $\lVert (a, b) \rVert = \sqrt{a^2 + b^2}$, so dividing a vector by its norm keeps its direction and makes its length exactly 1. This **power method** is how Google's original PageRank found the most important pages on the web.

<video src='/mysite/public/files/linalg/EIG_PowerIteration.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Where eigenvectors fall short

Eigen-decomposition is powerful but limited: rotations have no real eigenvectors, shears don't have enough of them, eigenvectors are generally not perpendicular (so eigen-coordinates are skewed), and for a non-square matrix (say 1000 users by 50 movies) $A\vec{v} = \lambda\vec{v}$ doesn't even make sense because input and output live in different spaces. We want a decomposition that **always exists**, uses **perpendicular** directions and works for **any shape**. The trick is to change the question from *"which directions don't turn?"* to *"which perpendicular directions stay perpendicular?"*

### The Singular Value Decomposition

Every matrix turns the unit circle into an ellipse. An ellipse has two perpendicular axes, and here is the key fact: there is always a pair of perpendicular unit vectors $\vec{v}_1, \vec{v}_2$ that the matrix sends exactly onto those axes,

$$A\vec{v}_1 = \sigma_1\vec{u}_1, \qquad A\vec{v}_2 = \sigma_2\vec{u}_2, \qquad \vec{v}_1 \perp \vec{v}_2,\ \ \vec{u}_1 \perp \vec{u}_2$$

The lengths $\sigma_1 \ge \sigma_2 \ge 0$ are the **singular values**: the most and the least the matrix stretches any unit vector. Here is the non-symmetric matrix $A = \begin{bmatrix} 4 & 1 \\\\ 0 & 3 \end{bmatrix}$ with $\sigma_1 = 3\sqrt{2} \approx 4.24$ and $\sigma_2 = 2\sqrt{2} \approx 2.83$:

<video src='/mysite/public/files/linalg/SVD_CircleToEllipse.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Collecting the $\vec{v}$'s into $V$, the $\vec{u}$'s into $U$ and the $\sigma$'s into $\Sigma$ gives the decomposition:

$$A = U\\,\Sigma\\,V^{\mathsf T}$$

It has the same "change coordinates, stretch, change back" shape as $P\Lambda P^{-1}$, but now both coordinate changes are **pure rotations** (no skewing), the input and output get **their own** rotations, and it exists for **every** matrix, including rotations, shears and rectangular matrices. Any linear transformation is a rotation, a stretch along the axes, and another rotation:

<video src='/mysite/public/files/linalg/SVD_RotateStretchRotate.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Computing the SVD from an eigenproblem

How do we find $V$ and $\Sigma$? Look at $A^{\mathsf T}A$:

$$A^{\mathsf T}A = V\Sigma^{\mathsf T}U^{\mathsf T}\\,U\Sigma V^{\mathsf T} = V\\,\Sigma^2\\,V^{\mathsf T}$$

since $U^{\mathsf T}U = I$ for a rotation. That is an eigen-decomposition! The right singular vectors are the **eigenvectors of $A^{\mathsf T}A$** and the singular values are the **square roots of its eigenvalues**. Because $A^{\mathsf T}A$ is symmetric, its eigenvectors are always real and perpendicular, which are exactly the guarantees plain eigen-decomposition was missing. For our example:

$$A^{\mathsf T}A = \begin{bmatrix} 16 & 4 \\\\ 4 & 10 \end{bmatrix}, \quad \lambda^2 - 26\lambda + 144 = (\lambda - 18)(\lambda - 8) = 0 \quad\Longrightarrow\quad \sigma = \sqrt{18},\ \sqrt{8} = 3\sqrt{2},\ 2\sqrt{2}$$

### Back to least squares: the pseudoinverse for any matrix

In the [previous post on least squares]({{< relref "posts/Math Foundations for AI/Linear Algebra/Least Squares Approximation for Linear Regression/index.md" >}}) we computed the pseudoinverse from the normal equations, $A^{+} = (A^{\mathsf T}A)^{-1}A^{\mathsf T}$, and saw that this breaks down for **rank-deficient** systems, where some columns are combinations of others, with the SVD as the way out. Here is why. When the columns of $A$ are dependent, $A^{\mathsf T}A$ is singular, so $(A^{\mathsf T}A)^{-1}$ doesn't exist, and there is no longer a single best fit: infinitely many $\vec{x}$ give the same smallest error. The SVD handles both problems at once:

$A^{+} = V\\,\Sigma^{+}U^{\mathsf T}$

where $\Sigma^{+}$ flips every non-zero singular value, $\sigma \to 1/\sigma$, and leaves the zeros as zeros. A zero singular value is a direction that $A$ crushes flat, and there is nothing to undo there, so the pseudoinverse simply ignores it. Of all the best-fit solutions, $\hat{x} = A^{+}\vec{b}$ is the shortest one.

For example, take

$A = \begin{bmatrix} 1 & 2 \\\\ 2 & 4 \\\\ 3 & 6 \end{bmatrix}, \quad \vec{b} = \begin{bmatrix} 1 \\\\ 2 \\\\ 2 \end{bmatrix}$

The second column is twice the first, so $A$ has rank 1 and $A^{\mathsf T}A = \begin{bmatrix} 14 & 28 \\\\ 28 & 56 \end{bmatrix}$ has determinant 0: the normal-equation formula fails. The SVD has one non-zero singular value, $\sigma_1 = \sqrt{70} \approx 8.37$, along $\vec{v}_1 = (1, 2)/\sqrt{5}$, and $\sigma_2 = 0$. Every $\vec{x}$ with $x_1 + 2x_2 = \tfrac{11}{14}$ fits $\vec{b}$ equally well, and $A^{+}$ picks the shortest of them, $\hat{x} = A^{+}\vec{b} = \left(\tfrac{11}{70}, \tfrac{22}{70}\right) \approx (0.157, 0.314)$. When $A$ has full rank, every singular value is non-zero and $V\\,\Sigma^{+}U^{\mathsf T}$ gives exactly the $(A^{\mathsf T}A)^{-1}A^{\mathsf T}$ of the previous post.

### Low-rank approximation: keep the big stretches

For a large matrix the SVD is a sum of simple rank-one layers, ordered by importance:

$$A = \sigma_1\vec{u}_1\vec{v}_1^{\mathsf T} + \sigma_2\vec{u}_2\vec{v}_2^{\mathsf T} + \sigma_3\vec{u}_3\vec{v}_3^{\mathsf T} + \dots$$

Singular values usually fall off quickly, so the first few layers carry most of the information. Keeping only the first $k$ gives the **best possible** rank-$k$ approximation of $A$ (the theorem of Eckart and Young, 1936). Treating the photo of the Raspberry Pi 5 from the private cloud series as a matrix of pixel brightnesses, a handful of layers already shows the board, and 80 layers keep 99.8% of the energy:

<video src='/mysite/public/files/linalg/SVD_LowRankApproximation.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

This one idea is image compression, noise removal, recommendation systems (a user × movie matrix is approximately low rank) and principal component analysis. It is also why LoRA can fine-tune a large language model by learning only a low-rank update to its weight matrices.

### Application: recommendations with collaborative filtering

A movie recommender starts from a ratings matrix $R$: one row per user, one column per movie, and a star rating wherever a user rated a movie. In the [MovieLens 100K](https://grouplens.org/datasets/movielens/100k/) dataset from GroupLens, $R$ is $943 \times 1682$, and only about 5% of its entries are filled. That's the matrix real data produces: rectangular, non-symmetric and mostly empty. The idea behind collaborative filtering is the low-rank one above: people's tastes vary along a few hidden directions (action or drama, light or dark, old or new), so $R$ should be close to a product of two thin matrices,

$$R \approx P\\,Q^{\mathsf T}$$

with a $k$-dimensional *factor vector* $\vec p_u$ for each user and $\vec q_i$ for each movie, and a predicted rating $\vec p_u \cdot \vec q_i$.

On a small made-up example, the gaps fill like this: every missing rating is the dot product of its user's row of $P$ and its movie's column of $Q^{\mathsf T}$.

<video src='/mysite/public/files/linalg/ALS_CollaborativeFiltering.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

The SVD would give the best such product, but it needs every entry, and 95% are missing. **Alternating least squares (ALS)** fits $P$ and $Q$ to the observed ratings only. Fix $Q$, and each user's $\vec p_u$ becomes an ordinary least squares problem, solved with the normal equations from the [previous post on least squares]({{< relref "posts/Math Foundations for AI/Linear Algebra/Least Squares Approximation for Linear Regression/index.md" >}}), with a small penalty $\lambda$ that keeps the factors from overfitting:

$$\big(Q_u^{\mathsf T}Q_u + \lambda I\big)\\,\vec p_u = Q_u^{\mathsf T}\vec r_u$$

Here $Q_u$ holds the factor vectors of the movies user $u$ rated, and $\vec r_u$ their ratings. Then fix $P$ and solve for each movie the same way, and repeat. Every step is a small, symmetric $k \times k$ system, and each user (or movie) can be solved independently, which is why Spark's `pyspark.ml.recommendation.ALS` scales the same algorithm to millions of users.

On MovieLens 100K, trained on 80,000 ratings and tested on the other 20,000, the error of the predicted rating (RMSE, lower is better) was as follows, with $\lambda$ scaled by each user's or movie's number of ratings, as Spark does:

| Method | Test RMSE |
|---|---|
| Predict each movie's average rating | 1.033 |
| Truncated SVD on the matrix with the blanks filled in | 0.994 |
| ALS with $k = 10$ factors | 0.958 |
| ALS on top of per-user and per-movie average offsets | 0.940 |

Nobody told the model about genres, yet the factors find them: the movies whose factor vectors point closest to *Star Wars (1977)* are *The Empire Strikes Back*, *Young Frankenstein*, *Raiders of the Lost Ark*, *Return of the Jedi* and *The Princess Bride*.

*MovieLens data: F. Maxwell Harper and Joseph A. Konstan, "The MovieLens Datasets: History and Context", ACM Transactions on Interactive Intelligent Systems 5(4), 2015.*

### Conclusion

Eigenvectors find the directions a square matrix leaves on their own line, and eigenvalues tell us how much they stretch. When there are enough of them, the matrix is just a set of stretches in the right coordinates, which makes its powers and long-run behaviour easy to understand. The Singular Value Decomposition removes every restriction: for any matrix it finds perpendicular directions that map to perpendicular directions, ranks them by how much they matter, and lets us keep only what matters most. Rotate, stretch, rotate: that is the geometry behind PCA, recommender systems and the low-rank tricks of modern AI.
