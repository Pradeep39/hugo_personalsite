---
title: "3. Higher Dimensional Systems of Linear Equations"
date: 2025-12-31
description: "Linear systems in four or more dimensions: from Hinton's tesseract to solving and picturing higher-dimensional systems with matrices."
menu:
  sidebar:
    name: 3. Higher Dimensional Systems of Linear Equations
    identifier: systems-of-linear-equations-high-dimensions
    parent: linalg
    weight: 14
tags: ["Linear Algebra", "Math for AI", "Linear Equations", "Higher Dimensions"]
categories: ["Math for AI"]
images: ["hero.png"]
---
### Introduction to Higher Dimensions

In 1904, in his book "The Fourth Dimension", British Mathematician Charles Hinton coined the term "tesseract" for a four-dimensional cube that doesn't exist as an object in our physical reality. To help visualize this, consider how a three-dimensional cube casts a two-dimensional shadow on a wall. Similarly, a tesseract can be imagined as a three-dimensional "shadow" from a four-dimensional space. A perfect artistic interpretation of the tesseract is the iconic Tesseract scene in Christopher Nolan's film Interstellar, where Cooper enters a 4D construct (visualized as a 3D bookshelf in 5D space). Falling into the black hole allows Cooper to perceive time as a physical dimension and manipulate gravity to communicate with his daughter, Murph, across different points in her past. It's a representation of higher dimensions where time isn't linear but a navigable landscape.

In our familiar view of the world, length, width, and height can largely be described by Euclid's Geometry. Comprehending higher dimensionality requires non-Euclidean geometric frameworks. In 1905, Einstein published his Special Theory of Relativity, how speed affects mass, time, and space, and introduced the world to the most famous equation in science: E = mc², all in the absence of Gravity. The German mathematician Hermann Minkowski, inspired by Einstein's work, conceptualized Minkowski space in 1908, introducing four-dimensional spacetime as a blend of spatial and temporal dimensions. This revolutionary idea paved the way for Einstein's theory of general relativity in 1915, where gravity is explained as the curvature of spacetime. 

The first three dimensions, loosely mapped to Euclid's geometry, are merely what our brains can visualize, so I will keep this writing to 3-dimensional systems of equations and matrix representations. Our visual intuition beyond these 3 dimensions hits a dead-end, and we shall let Mathematics take over and free us from constraints of our physical reality.

### Rank, Singularity and Non-Signularity

For a simple two dimensional system, its easy to visualize that when the lines represented by the two equations intersect, the system has a positive determinant with a unique solution. We otherwise refer to such systems as non-singular systems of equation. Similarly if your system represents two parallel lines or the same line on the XY plane, then you will see the coefficient matrix yield a zero determinant. See below to visualize an example each for non-singular, singular systems with no solution, and singular systems with infinetely many solutions. 

<video src='/mysite/public/files/linalg/SOE_plots_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

For a Three-dimensional system of equations, each equation with non-zero coefficients for x, y, and z represents a plane. If such systems are non-singular and have a non-zero determinant, it implies that the three planes intersect at a single point in 3D space. See and explore the interactive Desmos graph below to visualize the point (2, 2, 2) where the three planes intersect. Speaking of Desmos (www.desmos.com), it is a free powerful suite of mathematical tools for 2D and 3D graphs, geometry etc.,

$$\begin{cases} x + y + z &= 6 \\\\ x + y - z &= 2 \\\\ 2x + y + z &= 8 \end{cases}$$​	

<video src='/mysite/public/files/linalg/SOE_nonsingular_plot_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

<b> Interactive 3D view (drag to rotate) </b>
<iframe  src='https://www.desmos.com/3D/zwmk3dnrjd' width=100% height="500px"></iframe>

The rank of all non-singular matrix, defined as the number of linearly independent rows, is the same as the dimension (number of rows or columns) of the square matrix. In such systems, every equation is independent and provides unique information. Independence can also be tested across columns; row rank and column rank both refer to the maximum number of linearly independent rows or columns, and these values are always equal.

Let's examine another system that is singular but has infinitely many solutions. Testing for row independence its evident third equations is sum of first and second. From this we can infer the rank of the coefficient matrix as 2. Graphing the equations gives two intersecting planes, matching the rank. Here, there are infinitely many solutions: every point on the line defined by x + y = 1 at z = 1 is a solution.

$$\begin{cases} x + y + z &= 2 \\\\ x + y + 2z &= 3 \\\\ 2x + 2y + 3z &= 5 \end{cases}$$


<video src='/mysite/public/files/linalg/SOE_Singular_Rank2_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

<b> Interactive 3D view (drag to rotate) </b>
<iframe src='https://www.desmos.com/3d/8qxykaowsr' width=100% height="500px"></iframe>

Let's review the system below, which is singular and has infinitely many solutions. Testing for row independence, we can infer that only one row is independent, as the second and third equations are multiples of the first, implying they all represent the same plane in 3D space, with the coefficient matrix having rank 1. Graphing the equations gives all three parallel planes overlaid on a single plane. Hence, the solutions for this system.

$$\begin{cases} x + y + z &= 2 \\\\ 2x + 2y + 2z &= 4 \\\\ 3x + 3y + 3z &= 6 \end{cases}$$

<video src='/mysite/public/files/linalg/SOE_Singular_Rank1_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

<b> Interactive 3D view (drag to rotate) </b>
<iframe src='https://www.desmos.com/3d/pj9z9wokxo' width=100% height="500px"></iframe>

Let's look at another system that is singular with no solution. Testing for row independence we can infer only one row is independent with rank of the coefficient matrix as 1. Graphing the equations gives three parallel planes. Here, there are no solutions.

$$\begin{cases} x + y + z &= 2 \\\\ 2x + 2y + 2z &= 3 \\\\ 3x + 3y + 3z &= 5 \end{cases}$$

<video src='/mysite/public/files/linalg/SOE_Inconsistent_v2.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

<b> Interactive 3D view (drag to rotate) </b>
<iframe src='https://www.desmos.com/3d/ihstq8cjsn' width=100% height="500px"></iframe>

### Gauss-Jordan Elimination in Higher Dimensions
The intuition we gained from Gauss-Jordan Elimination still applies in higher dimensions, but it's hard to visualize the alien 3D coordinate plane where our journey starts. Let's take a system of equations with rank 3, which we reviewed previously, that has a unique solution. See how we progress and reach our reduced row echelon form.

$$\small\text{Step 0 : Augmented Matrix} \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 6 \\\\ 1 & 1 & -1 & 2 \\\\ 2 & 1 & 1 & 8 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ x + y - z &= 2 \\\\ 2x + y + z &= 8 \end{cases}$$ 

$$\small\text{Step 1 : (Row3 - 2 * Row1) * -1 } \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 6 \\\\ 1 & 1 & -1 & 2 \\\\ 0 & 1 & 1 & 4 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ x + y - z &= 2 \\\\   y + z &= 4 \end{cases}$$ 

$$\small\text{Step 2 : (Row2 - Row1) * -1} \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 6 \\\\ 0 & 0 & 2 & 4 \\\\ 0 & 1 & 1 & 4 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ 2z &= 4 \\\\   y + z &= 4 \end{cases}$$ 

$$\small\text{Step 3 : Swapping Row3 with Row2 yields Row Echelon Form} \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 6 \\\\ 0 & 1 & 1 & 4 \\\\ 0 & 0 & 2 & 4 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ y + z &= 4 \\\\  2z &= 4 \end{cases}$$ 

$$\small\text{Step 4 : (Row3) / 2} \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 6 \\\\ 0 & 1 & 1 & 4 \\\\ 0 & 0 & 1 & 2 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ y + z &= 4 \\\\  z &= 2 \end{cases}$$ 

$$\small\text{Step 5 : (Row2 - Row3)} \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 6 \\\\ 0 & 1 & 0 & 2 \\\\ 0 & 0 & 1 & 2 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ y &= 2 \\\\  z &= 2 \end{cases} $$

$$\small\text{Step 6 : (Row1 - (Row2+Row3)) yields Reduced Row Echelon Form} \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  0 & 0 & 2 \\\\ 0 & 1 & 0 & 2 \\\\ 0 & 0 & 1 & 2 \end{array}\end{bmatrix} \longmapsto \begin{cases} x &= 2 \\\\ y &= 2 \\\\  z &= 2 \end{cases} $$

$$\small\color{green}\text{Final Solution in simplified form: }$$ $$\color{green}\begin{cases} x &= 2 \\\\ y &= 2 \\\\ z &= 2 \end{cases}$$

For singular 3D systems with rank 2 or 1, such as the one we saw earlier, the reduced row echelon form yields a coefficient matrix with as many zero rows as there are dependent rows, i.e., the difference between dimension and rank.

Singular System with infintely many solutions:
$$\begin{cases} x + y + z &= 2 \\\\ 2x + 2y + 2z &= 4 \\\\ 3x + 3y + 3z &= 6 \end{cases}$$

$$\small\text{ Row Echelon Form : } \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 2 \\\\ 0 & 0 & 0 & 0 \\\\ 0 & 0 & 0 & 0 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 2 \\\\ 0 = 0 \\\\  0 = 0 \end{cases} $$

The fact that there is no contradiction in the equalities of LHS and RHS in the second and third rows implies that this system has infinitely many solutions. This means that a subset of planes intersect on a line or a plane. 

Singular System with no solution:
$$\begin{cases} x + y + z &= 2 \\\\ 2x + 2y + 2z &= 3 \\\\ 3x + 3y + 3z &= 5 \end{cases}$$

$$\small\text{ Row Echelon Form : } \\\\ \begin{bmatrix}\begin{array}{ccc|c} 1  &  1 & 1 & 2 \\\\ 0 & 0 & 0 & -1 \\\\ 0 & 0 & 0 & -1 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 2 \\\\ 0 = -1 \\\\  0 = -1 \end{cases} $$

The fact that there is a contradiction in the equalities of LHS and RHS (0=-1) in the second and third rows implies that this system has no solutions. This also implies that the system represents a set of parallel planes evident in the graph we visualized earlier.

### Conclusion
These fundamental operations of linear algebra, while simple in two or three dimensions, are the very heartbeat of today's modern Artificial Intelligence stack. From the neural networks that power large language models to the recommendation engines that drive e-commerce, the manipulation of matrices in high-dimensional spaces is what makes it all possible. Each time a neural network "learns," it is adjusting a vast matrix of weights. Every image processed by a computer vision system is first represented as a grid of numbers matrix. These are not just abstract mathematical exercises; they are the core computational mechanics that enable machines to understand, reason, and create. Join me in the next as we explore more advanced topics that build on this knowledge.
















  
  
















