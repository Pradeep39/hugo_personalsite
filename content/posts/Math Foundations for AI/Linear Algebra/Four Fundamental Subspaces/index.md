---
title: "4. Four Fundamental Subspaces"
date: 2026-01-05
description: "The four fundamental subspaces of a matrix, column space, null space, row space and left null space, and what they reveal about it."
menu:
  sidebar:
    name: 4. Four Fundamental Subspaces
    identifier: systems-of-linear-equations-four-subspaces
    parent: linalg
    weight: 14
tags: ["Linear Algebra", "Math for AI", "Vector Spaces", "Subspaces"]
categories: ["Math for AI"]
images: ["hero.png"]
---
### History of Linear Algebra
The invention of the Cartesian Coordinate System in 1637 by René Descartes connected the fields of geometry and algebra into analytic geometry. His work, primarily detailed in his influential book La Géométrie, showed how geometric points, lines, and planes could be represented by algebraic equations. In Cartesian geometry, lines and planes are represented by linear equations. Computing their intersections amounts to solving systems of linear equations. This is a core part of linear algebra. Later in 1848, the field of linear algebra continued to evolve when J.J. Sylvester introduced the term matrix, the Latin word for womb, to refer to an array of numbers. Later, his collaborator Arthur Cayley nurtured this nascent field by studying compositions of linear transformations. In 1855, he defined matrix multiplication so that the matrix of coefficients for the composite transformation ST is the product of the matrices for S and T. Arthur Cayley documented matrix multiplication, foundational to modern linear algebra, in his groundbreaking 1858 paper, A Memoir on the Theory of Matrices, published in the Philosophical Transactions of the Royal Society of London. 

In 19th century, an Italian Mathematician Giuseppe Peano formally defined a general algebraic structure Vector Space as a set of objects, and gave the 10 axiomatic rules that conform these objects to a vector space

### Definition of Vectors
Vectors are quantities with two values, which can be plotted as a magnitude (the length of a line)
and direction. For example Velocity is a vector as it has exactly those values (a quantiy of speed and a direction of motion). Consider the below simple system of equations

$$\begin{cases} 2x + y &= 3 \\\\ x + y &= 2  \end{cases}$$

Vector equation for the above system can be written as below

$$\text{x}\begin{bmatrix} 2 \\\\ 1 \end{bmatrix}\text{ + y}\begin{bmatrix} 1 \\\\ 1 \end{bmatrix}\text{ = }\begin{bmatrix} 3 \\\\ 2 \end{bmatrix}$$

To frame it in terms of vectors, we must determine how much to scale each left-side vector before adding them to obtain the vector on the right. For this system, no scaling is needed; both vectors use a scale factor of 1. So, the solution is x = 1, y = 1. Let's visualize this vector addition yielding the vector on the right.

<video src="/mysite/public/files/linalg/SOE_Vectors_v2.mp4" width=100% height=auto controls autoplay muted playsinline loop></video>

Contrasting this representation with the matrix representation we used in the previous post, the same system can be written as shown below, and the Guassian or Guass-Jordan elimination method yields a deterministic solution and scales well beyond 1000 dimensions (1000 unknowns in the system)

$$\begin{bmatrix}\begin{array}{cc|c} 2 & 1 & 3 \\\\ 1  &  1 & 2\end{array}\end{bmatrix}$$ 

Lets visualize our journey through the Guassian Elimination freeway, we find our Reduced Row Echelon Form exit in just three steps.

<video src="/mysite/public/files/linalg/SOE_Adv_1_v2.mp4" width=100% height=auto controls autoplay muted playsinline loop></video>

### Axiomatic definition of a Vector Space

For all vectors $\vec{u},\vec{v},\vec{w}$ in vector Space $V$ and all scalars $k$ and $m$, we call $V$ a vector space, if

$$\vec{u} + \vec{v} \text{ is in V} \tag{1}$$
$$\vec{u} + \vec{v} = \vec{v} + \vec{u} \tag{2}$$
$$\vec{u}\text{ + (}\vec{v}\text{ + }\vec{w}\text{) = (}\vec{u}\text{ + }\vec{v}\text{) + }\vec{w} \tag{3}$$
$$\text{There exists a zero Vector, such that}$$
$$\text{   0 + }\vec{u}\text{ = }\vec{u}\text{ + 0 = }\vec{u} \tag{4}$$
$$\text{There exists a negative of $\vec{u}$, such that}$$
$$\text{   }\vec{u}\text{ + (-}\vec{u}\text{) = (-}\vec{u}\text{) + }\vec{u}\text{ = 0} \tag{5}$$
$$k\vec{u}\text{ is in V} \tag{6}$$
$$k(\vec{u}+\vec{v})\text{ = }k\vec{u}\text{ + }k\vec{v} \tag{7}$$
$$(k + m)\vec{u} = k\vec{u} + m\vec{u} \tag{8}$$
$$k(m\vec{u}) = (km)\vec{u} \tag{9}$$
$$1\vec{u} = \vec{u} \tag{10}$$

### Representing and Solving Linear Equations $A\vec{x} = \vec{b}$

A system of equations $\begin{cases} x + y + z &= 6 \\\\ x + y - z &= 2 \\\\ 2x + y + z &= 8 \end{cases}$ ,can be represented as $A\vec{x} = \vec{b}$ , 

where, $A = \begin{bmatrix} 1  &  1 & 1 \\\\ 1 & 1 & -1 \\\\ 2 & 1 & 1 \end{bmatrix}$ , $\vec{x} = \begin{bmatrix} x \\\\ y \\\\ z \end{bmatrix}$ and $\vec{b} = \begin{bmatrix} 6 \\\\ 2 \\\\ 8 \end{bmatrix}$

its evident that the matrix A multipled by matrix x gives the LHS of our system of equations. Expressing this in vector equations

$\begin{bmatrix} 1  \\\\  1 \\\\ 1 \end{bmatrix}$ x + $\begin{bmatrix} 1  \\\\  1 \\\\ -1 \end{bmatrix}$ y + $\begin{bmatrix} 2 \\\\ 1 \\\\ 1 \end{bmatrix}$ z = $\begin{bmatrix} 6 \\\\ 2 \\\\ 8 \end{bmatrix}$

The unique solution (2,2,2), solved earlier using gauss-jordan elimination, in terms of the above vectors implies that the three column vectors should first be scaled 2x and then added to yield the solution or the column vector on RHS.

### Span of a Vector(s) 
Before we discuss subspaces, An important concept to understand is the span of a vector or vectors. Span of a single vector v are all vectors that are scaled multiples of v, forming a line through the origin. Span of two non-parallel vectors $\(\vec{v},\vec{w}\)$ are all linear combination of vectors of the form $\(a\vec{v}+b\vec{w}\)$, which covers the entire plane if they are in 2D space.

### Four Fundamental Subspaces

A subspace of a vector space is a set of vectors that satisfies a key requirement of containing the zero vector. The four fundamental subspaces of a matrix $A$ in $A\vec{x} = \vec{b}$ are

1. $\text{Column Space - } C(A)$, the span of columns or column vectors.
2. $\text{Row Space - } C(A^{T})$, the span of columns or column vectors of transposed $A$ i.e., $A^{T}$. 
3. $\text{Null Space or Kernel - } \Nu(A)$ consists of all solutions for x in $A\vec{x} = \vec{0}$. The vectors in this subspace are orthogonal to vectors in Row Space - $C(A^{T})$.
4. $\text{Left Null Space - }\Nu(A^{T})$ consists of all solutions for x in $A^{T}\vec{x}=\vec{0}$. The vectors in this subspace are orthogonal to vectors in Column space - $C(A)$.

### Geneneralizing the Four Fundamental Subspaces
Real-world application of solving systems of linear equations, most often requires us to deal with non-square matrices. Generalizing the fundamental subspaces for a non-square matrix of dimension $m$ x $n$, the dimension of the four subspaces is inferred using the column rank of $A$, $r$ as below.

* Row Space $C(A^{T})$ dimension is $r$
* Column Space $C(A)$ dimension is $r$
* Null Space $\Nu(A)$ dimension is $n - r$
* Left Null Space $\Nu(A^{T})$ dimension is $m - r$

Below Infographic helps firm up the four fundamental subspaces and their dimensions

<video src='/mysite/public/files/linalg/Four_Subspaces_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Some key take aways from observing these subspaces
* The equation $A\vec{x} = \vec{b}$ is solvable if and only if b is in the column space of A. otherwise the system is inconsistent with no solutions.

* For all non-singular systems of equations the null space contains only the zero vector. This is called the trivial null space. In contrast null space of singular matrices contains non-trivial (non-zero) vectors meaning there are non-zero solutions $x$ to the equation $A\vec{x} = \vec{0}$.

* The dimension of column space gives the number of independent columns also known as column rank. The dimension of row space gives the number of independent rows also known as row rank.

* For all matrices, the dimension of row space is always equal to the dimension of column space and hence the column rank and row rank are equal and generally referred to as rank of a matrix.

* All vectors in Null Space $\Nu(A)$ are perpendicular to every vector in the row space. In other words, Null Space $\Nu(A)$ is the orthogonal complement of the row space $C(A^{T})$ (in $R^{n}$).

* All vectors in Left Null Space $\Nu(A^{T})$ are perpendicular to every vector in the column space. In other words, Null Space $\Nu(A^{T})$ is the orthogonal complement of the column space $C(A)$ (in $R^{m}$).

* All non-singular square matrices, i.e., matrices with a non-zero determinant, are full rank matrices. In other words, for all non-singular matrices, the number of independent rows and columns both equal the dimension of the square matrix. This also means that the coefficient matrix of the system $A\vec{x}=\vec{b}$ is solvable, and $\vec{b}$ is in the column space of A.

### Conclusion
The four fundamental subspaces that define the Fundamental Theorem of Linear Algeba isn't just mathematical elegance, it's the foundation for understanding everything from solving systems of equations to machine learning algorithms. Our exploration of these subspaces led us to understand interactions between these subspaces for a real m×n matrix $A$ in the linear system of equations expressed by $A\vec{x}=\vec{b}$. Given A is a mxn non-square matrix, we were able to discern whether spaces in question are subspaces of $R^{m}$ or $R^{n}$, which subspaces are orthogonal to one another, and how the matrix A maps various vectors $\vec{x}$ relative to the subspace in which $\vec{x}$ lies. See you in the next. 



















  
  
















