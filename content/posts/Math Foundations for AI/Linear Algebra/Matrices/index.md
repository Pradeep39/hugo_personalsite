---
title: "1. Gentle Introduction to Matrices and Linear Algebra"
date: 2025-12-24
description: "A gentle introduction to matrices as transformations of space: the intuition behind linear algebra and the matrix operations at the core of AI."
menu:
  sidebar:
    name: 1. Gentle Introduction to Matrices and Linear Algebra
    identifier: matrices-linear-transforms
    parent: linalg
    weight: 14
tags: ["Linear Algebra", "Math for AI", "Matrices"]
categories: ["Math for AI"]
images: ["hero.png"]
---
### Introduction
Linear algebra provides the foundational framework for data manipulation in artificial intelligence. It enables crucial operations such as data preprocessing, transformation, and model optimization through the use of vectors and matrices. In neural networks, matrix operations are central to the training and inference processes, forming the computational core that ensures both efficiency and high performance. A matrix is most intuitively understood as a transformation of space. For instance, multiplying by a `1 x 1` matrix transforms a one-dimensional space, such as a line. A `2 x 2` matrix transforms two-dimensional space, while a `3 x 3` matrix transforms three-dimensional space. More generally, an `n x n` matrix represents a transformation of n-dimensional space. Viewing matrices this way provides a deeper and more unified understanding of matrix operations, especially multiplication, as compositions of transformations rather than mere numerical operations.


### Two Dimensional (2D) Linear Transforms 

#### Unit Square as a matrix
To gain some intuition, focus on a 2D space with a unit square represented by the 2x4 matrix below. Note that the columns are essentially the co-ordinates of the unit square (0,0), (1,0), (0,1) and (1,1). 

$$\begin{bmatrix}0 & 1 & 1 & 0 \\\\ 0 & 0 & 1 & 1\end{bmatrix}$$

#### Unit square in the coordinate plane
![Unit square represented in the coordinate plane with basis vectors](/mysite/public/files/linalg/unit_square_v2.png)

#### Unit Square intact
If you consider a transformation that keeps the unit square intact, you can represent that transformation as a matrix multiplication with the 2x2 matrix $\begin{bmatrix}1 & 0 \\\\ 0 & 1\end{bmatrix}$ . This matrix multiplication preserves the square's area one square unit; hence, this matrix is often called an identity matrix.

$$\begin{bmatrix}1 & 0 \\\\ 0 & 1\end{bmatrix}\begin{bmatrix}0 & 1 & 1 & 0 \\\\ 0 & 0 & 1 & 1\end{bmatrix} = \begin{bmatrix}0 & 1 & 1 & 0 \\\\ 0 & 0 & 1 & 1\end{bmatrix}$$

#### Unit Square Scaled by 4x

If you consider a transformation that scales this unit square by 4x its area, you can represent that transformation as a matrix multiplication with the following 2x2 matrix.

$$\begin{bmatrix}2 & 0 \\\\ 0 & 2\end{bmatrix}$$

The determinant of a 2x2 matrix is the scaling factor by which the area of a 2D shape increases or decreases after the transformation. For a 2x2 matrix notated as $$\begin{bmatrix}a & b \\\\ c & d\end{bmatrix}$$ determinant can be calculated as `ad - bc`. The determinant in this case is 4, implying a scaling factor of 4 times the area of the original shape.

$$\begin{bmatrix}2 & 0 \\\\ 0 & 2\end{bmatrix}\begin{bmatrix}0 & 1 & 1 & 0 \\\\ 0 & 0 & 1 & 1\end{bmatrix} = \begin{bmatrix}0 & 2 & 2 & 0 \\\\ 0 & 0 & 2 & 2\end{bmatrix}$$

You can visualize this transformation on a 2D coordinate plane as below:

<video src='/mysite/public/files/linalg/unit_square_4x_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

#### Unit Square Scaled by 3x 
To gain a better intuition for the formula of determinant, consider the transformation of the unit square into a rhombus with area 3. This transformation can be represented as a matrix multiplication with the 2x2 matrix $\begin{bmatrix}2 & 1 \\\\ 1 & 2\end{bmatrix}$ where the anti-diagonal terms are both positive 1. This matrix transforms the square and increases the area of the unit square by a factor of 3, but in doing so, the shape no longer remains a square; rather, it becomes a rhombus with area 3. Hence, the determinant of the above matrix is 3. 

$$\begin{bmatrix}2 & 1 \\\\ 1 & 2\end{bmatrix}\begin{bmatrix}0 & 1 & 1 & 0 \\\\ 0 & 0 & 1 & 1\end{bmatrix} = \begin{bmatrix}0 & 2 & 3 & 1 \\\\ 0 & 1 & 3 & 2\end{bmatrix}$$

<video src='/mysite/public/files/linalg/unit_square_3x_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

One of the most beautiful ways to think about these transformations more evident in the above transformation orchestrated through matrix multiplication, are the basis unit vectors; green vector (1,0) and red vector (0, 1) transforming into vectors (2,1) and (1,2) squishing and stretching to create a new coordinate plane that transforms the figure in that system. You can observe this phenomenon by following the red and green basis vectors above.

Notice that the determinant or the scaling factor of this 2x2 matrix is `3`. You can compute this using the familiar formula `ad-bc` that was introduced in the previous section. Comprehending the effects of diagonal and anti-diagonal elements on the transformation, diagonal elements a and d in this case cause the stretching of the figure, and the anti-diagonal elements b and c  cause squishing of the figure. This explains why the product of the anti-diagonal elements `bc` is subtracted from the product of the diagonal elements `ad` to arrive at the determinant.  For a clear geometric understanding of why the product of the anti-diagonal elements (bc) of a 2x2 matrix is subtracted from the product of the diagonal elements (ad), to arrive at the determinant see below. 

<video src='/mysite/public/files/linalg/determinant_formula_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Mathematically, the determinant of a matrix can be computed as the sum of the products of the entries in any chosen row (or column) and their corresponding cofactors. The cofactor of an entry in a matrix is the signed determinant of the smaller matrix left after removing that entry’s row and column. For a 2×2 matrix $\begin{bmatrix}a & b \\\\ c & d\end{bmatrix}$ removing the row and column of $a$ leaves a 1x1 matrix $\begin{bmatrix}d\end{bmatrix}$. so the cofactor of $a$ is positive determinant of 1x1 matrix $\begin{bmatrix}d\end{bmatrix}$ yielding $+d$. Removing the row and column of $b$ leaves a 1x1 matrix $\begin{bmatrix}c\end{bmatrix}$. So the cofactor of $b$ in this case is negative determinant of $\begin{bmatrix}c\end{bmatrix}$ yielding $-c$. The signs of cofactors follow a checkerboard pattern: a cofactor is negative whenever the sum of row and column indices of the term is odd. Geometrically, these negative signs correlate with how parts of the unit square “squish,” producing the net area represented by the absolute value of determinant. The same mathematical understanding can be applied to calculate determinant of higher dimensional matrices.

#### Unit Square scaled by 3x with rotation

An interesting transformation worth comprehending is when the transformation includes rotation. Consider the following variant of the 2x2 matrix with additive inverses of corresponding elements of the previous 2x2 matrix.

$$\begin{bmatrix}-2 & -1 \\\\ -1 & -2\end{bmatrix}$$

This still yields the same determinant 3 implying a similar transformation as in previous section, but the subtle difference to note is the additional rotation of the basis vectors and the figure by 180 degrees. 

<video src='/mysite/public/files/linalg/unit_square_3x_180r_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

An important observation to note is the additive inverses of the elements in the previous matrix are causing additional rotation effect.

#### Unit Square scaled by 3x with negative determinant

Another noteworthy transformation is when the determinant of a 2x2 matrix is negative. Consider the following variants of the 2x2 matrix, both of which yield a negative determinant of -3. Before you scroll further, pause and ponder what transformation this might yield.

$$\begin{bmatrix}2 & 1 \\\\ -1 & -2\end{bmatrix}\begin{bmatrix}-2 & -1 \\\\ 1 & 2\end{bmatrix}$$

<b> Unit Square scaled 3x and mirrored across the x-axis </b>
$$\begin{bmatrix}2 & 1 \\\\ -1 & -2\end{bmatrix}$$
<video src='/mysite/public/files/linalg/unit_square_3x_flipA_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

<b> Unit Square scaled by 3x and mirrored across the y-axis </b>
$$\begin{bmatrix}-2 & -1 \\\\ 1 & 2\end{bmatrix}$$
<video src='/mysite/public/files/linalg/unit_square_3x_flipB_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Notice that the negative determinant of -3 still scales the area of the figure by the same factor (3x), but the negative sign tells us the orientation of the plane is flipped, much like looking at the figure in a mirror. Watch the basis vectors: in the original plane the red vector (0, 1) sits counter-clockwise from the green vector (1, 0), and after this transformation it sits clockwise from it. The additive inverses of the second row elements mirror the figure across the x-axis, and the additive inverses of the first row elements mirror it across the y-axis. No rotation on its own can do this, because a rotation never changes the sign of the determinant.

#### Unit Square scaled by 3x with a 90 degree rotation

So what does a genuine 90-degree rotation look like? Multiplying our earlier matrix by the rotation matrix $\begin{bmatrix}0 & 1 \\\\ -1 & 0\end{bmatrix}$, which turns every vector 90 degrees clockwise, gives

$$\begin{bmatrix}0 & 1 \\\\ -1 & 0\end{bmatrix}\begin{bmatrix}2 & 1 \\\\ 1 & 2\end{bmatrix} = \begin{bmatrix}1 & 2 \\\\ -2 & -1\end{bmatrix}$$

Its determinant is still 3, so the area is scaled 3x exactly as before, but this time the figure and the basis vectors are simply turned 90 degrees clockwise without being mirrored.

<video src='/mysite/public/files/linalg/unit_square_3x_90cw_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Higher Dimension (3D) Linear Transforms 
Taking this to the higher dimension, consider a 3x3 matrix below

$$A = \begin{bmatrix}a & b & c \\\\ d & e & f \\\\ g & h & i\end{bmatrix}$$ 

The Determinant for the above higher dimensional matrix det (A) using the first row is given as 

$$det(A) = a * Cofactor(a) + b * Cofactor(b) + c * Cofactor(c)$$

$$det(A) = a * (-1)^{1+1} * det\begin{bmatrix}e & f \\\\ h & i\end{bmatrix} + b * (-1)^{1+2} * det\begin{bmatrix}d & f \\\\ g & i\end{bmatrix} + c * (-1)^{1+3} * det\begin{bmatrix}d & e \\\\ g & h\end{bmatrix}$$

$$det(A) = a * det\begin{bmatrix}e & f \\\\ h & i\end{bmatrix} - b * det\begin{bmatrix}d & f \\\\ g & i\end{bmatrix} + c * det\begin{bmatrix}d & e \\\\ g & h\end{bmatrix}$$ 

For an illustration, see the unit cube matrix below, represented as a 3×8 matrix. The 8 columns represent the 8 co-ordinates of the unit cube (0,0,0), (1,0,0), (0,1,0), (0,0,1), (1,1,0), (1,0,1), (0,1,1), and (1,1,1)

$$\begin{bmatrix}0 & 1 & 0 & 0 & 1 & 1 & 0 & 1 \\\\ 0 & 0 & 1 & 0 & 1 & 0 & 1 & 1 \\\\ 0 & 0 & 0 & 1 & 0 & 1 & 1 & 1\end{bmatrix}$$

Now consider a transformation represented by 3x3 matrix below. 

$$\begin{bmatrix} 1 & 1 & 1 \\\\ 1 & 1 & 1 \\\\ 1 & 1 & 1\end{bmatrix}$$

The determinant of the above matrix is 0. Before you scroll for the big reveal, Pause and Ponder as to what a determinant of 0 means?

#### Unit Cube scaled with a 3x3 matrix that has determinant 0 ####
<video src='/mysite/public/files/linalg/unit_cube_to_line_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

if you guessed it right, this transformation squishes the cube into a 1 dimensional line bounded with coordinates (0,0,0), (1,1,1), (2,2,2) and (3,3,3) that all fall on the same line.

$$\begin{bmatrix} 1 & 1 & 1 \\\\ 1 & 1 & 1 \\\\ 1 & 1 & 1\end{bmatrix}\begin{bmatrix}0 & 1 & 0 & 0 & 1 & 1 & 0 & 1 \\\\ 0 & 0 & 1 & 0 & 1 & 0 & 1 & 1 \\\\ 0 & 0 & 0 & 1 & 0 & 1 & 1 & 1\end{bmatrix} = \begin{bmatrix}0 & 1 & 1 & 1 & 2 & 2 & 2 & 3 \\\\ 0 & 1 & 1 & 1 & 2 & 2 & 2 & 3 \\\\ 0 & 1 & 1 & 1 & 2 & 2 & 2 & 3\end{bmatrix}$$

Now consider a transformation represented by 3x3 matrix below. 

$$\begin{bmatrix} 2 & 0 & 0 \\\\ 0 & 2 & 0 \\\\ 0 & 0 & 2\end{bmatrix}$$

The determinant of the above matrix is 8, which implies that the volume of the unit cube will be scaled by a factor of 8.

#### Unit Cube scaled with a 3x3 matrix that has determinant 8
<video src='/mysite/public/files/linalg/unit_cube_8x_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Evidently this transformation scales the volume of the cube by 8x implied by the determinant.

Just to nail the intuition for 3d transforms, lets consider another transform implied by the below 3x3 matrix.

$$\begin{bmatrix} 2 & 1 & 1 \\\\ 1 & 2 & 1 \\\\ 1 & 1 & 2\end{bmatrix}$$

The determinant of this matrix, is 4 which implies, the transformation will yield a 4x increase in volume. The transformed figure abviously will not be a cube anymore.

#### Unit Cube scaled with a 3x3 matrix that has determinant 4
<video src='/mysite/public/files/linalg/unit_cube_4x_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

The resulting figure is a special type of Parallelepiped called Rhombohedron which has all its faces as Rhombuses. if you calculate the volume of this figure using the formula 1/2 * d1 * d2 * h, it will result in the value 4 cubic units.

### Conclusion
Phew! That was a lot, but this beautiful notion of seeing matrix multiplications as a transformation of the basis vectors, the co-ordinate axes and shapes is the essence of linear algebra and the matrix operations that under pin the field of Deep Learning and AI in general.

























  
  
















