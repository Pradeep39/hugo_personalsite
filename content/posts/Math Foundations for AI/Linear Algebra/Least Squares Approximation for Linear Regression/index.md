---
title: "5. Least Square Approximation for Linear Regression"
date: 2026-01-14
description: "Least squares for linear regression: from Gauss to the normal equations and projections, fitting a line to data with linear algebra."
menu:
  sidebar:
    name: 5. Least Square Approximation for Linear Regression
    identifier: Least-Squares-linear-regression
    parent: linalg
    weight: 14
tags: ["Linear Algebra", "Math for AI", "Least Squares", "Linear Regression"]
categories: ["Math for AI"]
images: ["hero.png"]
---
### Invention of Least Squares method

Carl Friedrich Gauss, a German mathematician, astronomer, geodesist, and physicist, would later become one of the central figures in linear algebra. But his talent was evident from a very young age. On his first day of school, at the age of seven, his teacher assigned what was meant to be a time-consuming punishment to compute the sum 1+2+3+⋯+99+100. The expectation was that the class would spend the next hour grinding through arithmetic. Gauss, however, finished almost instantly.

Instead of performing 99 additions, Gauss recognized a structural symmetry in the problem. Pairing terms from opposite ends of the sequence $(1+100),(2+99),…,(50+51)$ he observed that each pair sums to the same constant, 101. With exactly 50 such pairs, the total becomes $ 50 x 101 = 5050 $ . Later In 1795,  at 18 years of age, he invented the method of least squares and the normal distribution to study the position of stars and other celestial bodies subject to random measurement errors. 

Imagine a situation where, $A\vec{x} = \vec{b}$ does not have a solution or in other words the coefficient matrix is a singular matrix with determinant 0. In such scenarios Method of least squares invented by Gauss approximates a solution.

### Invertibility of a matrix
Inverse of any matrix $A$ notated as $A^{-1}$ is a special matrix that yields an identity matrix (I) when multiplied with the original matrix i.e., $AA^{-1} = I$. When a matrix is invertible it means that the transformation induced by A is reversible. Evidently reversing a transformation is only possible when the determinant is non-zero where the transformation does not reduce the dimensionality of the space. All matrices with zero determinant collapse the space into lower dimension and as such the transformation becomes irreversible. From this we can infer that inverse of matrix exists only for non-singular matrices or matrices with non-zero determinant. This inverse transformation when applied to both sides of the equation $A\vec{x} = \vec{b}$ will yield the solution to $x$. See below

$$AA^{-1}\vec{x}=A^{-1}\vec{b}$$
$$I\vec{x}=A^{-1}\vec{b}$$
$$\vec{x}=A^{-1}\vec{b}$$

Traditional ways of computing inverse using minors, cofactors and adjugate is computationally very expensive. A slight variant of Gauss-Jordan elimination comes to the rescue here as well. From the system of linear equations $A\vec{x} = \vec{b}$, Instead of augmenting the matrix $A$ with the column $b$, we augment with the identity matrix $I$ of same size and follow the elementary row-wise elimination steps until we reach Reduced Row Echelon Form. As the coefficient matrix becomes identity matrix $I$, the augmented identity matrix transforms into $A^{-1}$.

$$\small\text{Step 0 : Augmented Matrix} \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  1 & 1 & 1 & 0 & 0 \\\\ 1 & 1 & -1 & 0 & 1 & 0 \\\\ 2 & 1 & 1 & 0 & 0 & 1 \end{array}\end{bmatrix} \longmapsto \begin{cases} x + y + z &= 6 \\\\ x + y - z &= 2 \\\\ 2x + y + z &= 8 \end{cases}$$

$$\small\text{Step 1 : (Row3 - 2 * Row1) * -1 } \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  1 & 1 & 1 & 0 & 0 \\\\ 1 & 1 & -1 & 0 & 1 & 0 \\\\ 0 & 1 & 1 & 2 & 0 & -1 \end{array}\end{bmatrix}$$

$$\small\text{Step 2 : (Row2 - Row1) * -1} \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  1 & 1 & 1 & 0 & 0 \\\\ 0 & 0 & 2 & 1 & -1 & 0 \\\\ 0 & 1 & 1 & 2 & 0 & -1 \end{array}\end{bmatrix}$$

$$\small\text{Step 3 : Swapping Row3 with Row2 yields Row Echelon Form} \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  1 & 1 & 1 & 0 & 0 \\\\  0 & 1 & 1 & 2 & 0 & -1\\\\  0 & 0 & 2 & 1 & -1 & 0 \end{array}\end{bmatrix}$$

$$\small\text{Step 4 : (Row3) / 2} \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  1 & 1 & 1 & 0 & 0 \\\\  0 & 1 & 1 & 2 & 0 & -1\\\\  0 & 0 & 1 & 1/2 & -1/2 & 0 \end{array}\end{bmatrix}$$

$$\small\text{Step 5 : (Row2 - Row3)} \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  1 & 1 & 1 & 0 & 0 \\\\  0 & 1 & 0 & 3/2 & 1/2 & -1\\\\  0 & 0 & 1 & 1/2 & -1/2 & 0 \end{array}\end{bmatrix}$$

$$\small\text{Step 6 : (Row1 - (Row2+Row3)) yields Reduced Row Echelon Form} \\\\ \begin{bmatrix}\begin{array}{ccc|ccc} 1  &  0 & 0 & -1 & 0 & 1 \\\\  0 & 1 & 0 & 3/2 & 1/2 & -1\\\\  0 & 0 & 1 & 1/2 & -1/2 & 0 \end{array}\end{bmatrix}$$

$$\small\color{green}\text{Final Solution for }A^{-1}\text{= }\begin{bmatrix} -1 & 0 & 1 \\\\   3/2 & 1/2 & -1\\\\ 1/2 & -1/2 & 0 \end{bmatrix}$$

One natural explanation of why this method works is the fact that the identity matrix in the alien co-ordinate plane from step 0 is the matrix A itself. At step 6, When we have shifted the alien basis vectors to the basis vectors in our homeland (1,0,0), (0,1,0) and (0,0,1), the augmented portion of the matrix now represents $A^{-1}$ in our homeland as we reversed the transformation effects of A.

### Pseudoinverse of Matrix & Least Squares Approximation
In real world, especially data science and AI applications, linear system of equations represented by $A\vec{x} = \vec{b}$ typically have no solution as coefficient matrix A is not invertible. The usual reason is: too many equations. There are more equations than unknowns ($m$ is greater than $n$ for the matrix A with dimension $m$ x $n$). In other words, the coefficient matrix A has more rows than columns and is a full rank matrix which is typical of the tabular data we deal with. For such inconsistent systems, $\vec{b}$ is not in the Column Space $C(A)$ and there exists an error $e = \vec{b} - A \vec{x}$ that we cannot always get down to zero. So, if we can get error e to be as small as possible, we can find $\hat{x}$ in Column Space $C(A)$ that is the closest vector to $\vec{x}$ and represents a least squares solution. This closest vector $\hat{x}$ in column Space $C(A)$ is always the orthogonal projection of b onto Column Space $C(A)$.

The term “least squares” comes from the fact that error e  given as $ b - Ax =  \begin{Vmatrix}\vec{b} - A \hat{x}\end{Vmatrix}$ is the square root of the sum of squares of entries of vector $\vec{b}- A\hat{x}$. So a least-squares solution minimizes the sum of the squares of the differences between the entries of $A\hat{x}$ and $\vec{b}$. In other words, a least-squares solution solves the equation as closely as possible, in the sense that the sum of the squares of the difference is minimized.

But how do we make error as small as possible considering the typical case where A is a rectangular full rank matrix with no solutions? The key idea here is, when A is a full rank matrix with no dependent columns, $A^{T}A$ always yields a consistent and invertible square matrix. Also, when you multiply $A^{T}$ on both sides of $A\vec{x}=\vec{b}$, the transforms into $A^{T}A\vec{x} = A^{T}\vec{b}$ while still holding the equality. As $A^{T}A$ is a square matrix that is consistent and invertible, we can solve for $A^{T}A\hat{x} = A^{T}\vec{b}$ either using the elegant Guass-Jordan elimination or as below using the inverse of $A^{T}A$.

$$\begin{pmatrix}A^{T}A\end{pmatrix}^{-1}\begin{pmatrix}A^{T}A\end{pmatrix}\hat{x} = \begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}\vec{b}$$

$$I\hat{x} = \begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}\vec{b}$$
    
$$\hat{x} = \begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}\vec{b}$$

Note that, When A is a full rank, rectangular matrix, and $m > n$, the system is otherwise referred to as an overdetermined system. The matrix given by $\begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}$ is known as the pseudoinverse of Matrix $A$ and is a generalization of inverse for all full rank non-invertible rectangular matrices with more rows than columns. 

$$A^{+} = \begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}$$

For underdetermined systems where there are fewer equations than unknowns (fewer rows than columns; $m < n$), with no solutions, the pseudoinverse is given as:

$$A^{+} = A^{T}\begin{pmatrix}AA^{T}\end{pmatrix}^{-1}$$

### Linear Regression Least Squares by Example

To illustrate least squares application by example, lets use the below dataset, which is a random sample of the  "Quinlan, R. (1993). Auto MPG [Data set] from UCI Machine Learning Repository ( https://doi.org/10.24432/C5859H )". The chosen random sample contains only numeric features, the last column MPG is the predictor or the vector $\vec{b}$ while the rest of the feature columns form the coefficient matrix $A$ in our system represented as $A\vec{x} = \vec{b}$

| Cylinders | Displacement | Horsepower | Weight | Acceleration | ModelYear | CarName | MPG |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 6 | 258 | 110 | 2962 | 13.5 | 71 | amc hornet sportabout (sw) | 18 |
| 6 | 198 | 95 | 2904 | 16 | 73 | plymouth duster | 23 |
| 8 | 350 | 165 | 4209 | 12 | 71 | chevrolet impala | 14 |
| 8 | 318 | 210 | 4382 | 13.5 | 70 | dodge d200 | 11 |
| 3 | 70 | 90 | 2124 | 13.5 | 73 | maxda rx3 | 18 |
| 5 | 131 | 103 | 2830 | 15.9 | 78 | audi 5000 | 20.3 |
| 4 | 98 | 79 | 2255 | 17.7 | 76 | dodge colt | 26 |
| 4 | 85 | 70 | 2070 | 18.6 | 78 | datsun b210 gx | 39.4 |


Scaling the features is an essential preprocessing step to ensure that all features contribute equally to the model's performance. The scaled version of A that we will use going forward is below. We also drop the column CarName, which doesn't affect the target MPG at this step. We will also add a new bias column to the left of the target MPG. This ensures that the approximate best fit solution we are about to find for the system of equations using least squares method is not constrained to pass through origin.

| Cylinders |  Displacement |  Horsepower |  Weight |  Acceleration |  ModelYear | Bias | MPG |
| --- | --- | --- | --- | --- | --- | --- | --- | ---|
| 0.31 |  0.61 |  0.14 |  -0.02 |  -0.74 |  -1.35 | 1 |  18 |
| 0.31 |  0.03 |  -0.25 |  -0.09 |  0.17 |  -0.81 | 1 |  23 |
| 1.48 |  1.49 |  1.57 |  1.45 |  -1.29 |  -1.35 | 1 |  14 |
| 1.48 |  1.18 |  2.75 |  1.66 |  -0.74 |  -1.63 | 1 |  11 |
| -1.45 |  -1.19 |  -0.38 |  -1.01 |  -0.74 |  -0.81 | 1 |  18 |
| -0.28 |  -0.61 |  -0.04 |  -0.17 |  0.13 |  0.55 | 1 |  20.3 |
| -0.86 |  -0.92 |  -0.66 |  -0.85 |  0.78 |  0.01 | 1 |  26 |
| -0.86 |  -1.05 |  -0.9 |  -1.07 |  1.11 |  0.55 | 1 |  39.4 |

We can now represent the coefficient matrix A in the above systems of equations expressed as $A\vec{x}=\vec{b}$ as below


$A = \begin{bmatrix} 0.31 & 0.61 & 0.14 & -0.02 & -0.74 & -1.35 & 1 \\\\ 
0.31 & 0.03 & -0.25 & -0.09 & 0.17 & -0.81 & 1 \\\\ 
1.48 & 1.49 & 1.57 & 1.45 & -1.29 & -1.35 & 1 \\\\ 
1.48 & 1.18 & 2.75 & 1.66 & -0.74 & -1.63 & 1 \\\\ 
-1.45 & -1.19 & -0.38 & -1.01 & -0.74 & -0.81 & 1 \\\\ 
-0.28 & -0.61 & -0.04 & -0.17 & 0.13 & 0.55 & 1 \\\\ 
-0.86 & -0.92 & -0.66 & -0.85 & 0.78 & 0.01 & 1 \\\\ 
-0.86 & -1.05 & -0.9 & -1.07 & 1.11 & 0.55 & 1 \end{bmatrix}$

Our target vector $\vec{b}$ is given as

$\vec{b} = \begin{bmatrix} 18 \\\\ 
23 \\\\ 
14 \\\\ 
11 \\\\ 
18 \\\\ 
20.3 \\\\ 
26 \\\\ 
39.4 \end{bmatrix}$

The linear regression least square solution for the above system is given as 

$ \hat{x} = A^{+}\vec{b} $

$ \text{Pseudoinverse(A), }A^{+} = \begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}$

$A^{T} = \begin{bmatrix} 0.31 &  0.31 &  1.48 &  1.48 &  -1.45 &  -0.28 &  -0.86 &  -0.86 \\\\ 
0.61 &  0.03 &  1.49 &  1.18 &  -1.19 &  -0.61 &  -0.92 &  -1.05 \\\\ 
0.14 &  -0.25 &  1.57 &  2.75 &  -0.38 &  -0.04 &  -0.66 &  -0.9 \\\\ 
-0.02 &  -0.09 &  1.45 &  1.66 &  -1.01 &  -0.17 &  -0.85 &  -1.07 \\\\ 
-0.74 &  0.17 &  -1.29 &  -0.74 &  -0.74 &  0.13 &  0.78 &  1.11 \\\\ 
-1.35 &  -0.81 &  -1.35 &  -1.63 &  -0.81 &  0.55 &  0.01 &  0.55 \\\\ 
1 &  1 &  1 &  1 &  1 &  1 &  1 &  1 \end{bmatrix}$

$A^{T}A = \begin{bmatrix} 8.2331 & 7.7405 & 8.2633 & 7.732 & -3.7699 & -4.5411 & 0.13 \\\\ 
7.7405 & 7.7226 & 7.691 & 7.3155 & -4.3234 & -4.741 & -0.46 \\\\ 
8.2633 & 7.691 & 11.5011 & 8.7758 & -5.4442 & -6.8043 & 2.23 \\\\ 
7.732 & 7.3155 & 8.7758 & 7.783 & -4.2248 & -4.4358 & -0.1 \\\\ 
-3.7699 & -4.3234 & -5.4442 & -4.2248 & 5.1932 & 5.0982 & -1.32 \\\\ 
-4.5411 & -4.741 & -6.8043 & -4.4358 & 5.0982 & 8.2192 & -4.84 \\\\ 
0.13 & -0.46 & 2.23 & -0.1 & -1.32 & -4.84 & 8 \end{bmatrix}$

$\begin{pmatrix}A^{T}A\end{pmatrix}^{-1} = \begin{bmatrix} 30.9593 & -15.5096 & 8.3386 & -28.9462 & -8.6611 & 2.435 & -4.037 \\\\ 
-15.5096 & 12.2082 & -1.3322 & 8.0415 & 3.9728 & 0.7322 & 2.5243 \\\\ 
8.3386 & -1.3322 & 5.2207 & -13.1453 & -2.5468 & 2.0504 & -1.0114 \\\\ 
-28.9462 & 8.0415 & -13.1453 & 38.0018 & 8.7154 & -5.1264 & 3.4086 \\\\ 
-8.6611 & 3.9728 & -2.5468 & 8.7154 & 3.1708 & -1.3321 & 0.9053 \\\\ 
2.435 & 0.7322 & 2.0504 & -5.1264 & -1.3321 & 1.7772 & 0.2223 \\\\ 
-4.037 & 2.5243 & -1.0114 & 3.4086 & 0.9053 & 0.2223 & 0.9442 \end{bmatrix}$

$\begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T} = \begin{bmatrix} 0.97 & 2.17 & -2.32 & 0.8 & 0.03 & 1.56 & -4.02 & 0.82 \\\\ 
0.89 & -2.23 & 1.22 & -0.47 & -0.66 & -0.97 & 1.78 & 0.45 \\\\ 
0.87 & -0.68 & -1 & 0.84 & 0 & 0.29 & -1.2 & 0.88 \\\\ 
-2.79 & 0.18 & 2.69 & -1.1 & 0.13 & -1.01 & 4.03 & -2.12 \\\\ 
-0.44 & -0.19 & 0.35 & 0.06 & -0.37 & -0.79 & 1.43 & -0.06 \\\\ 
0.4 & -0.72 & 0.02 & -0.09 & -0.24 & 0.69 & -0.56 & 0.5 \\\\ 
0.05 & -0.31 & 0.62 & -0.21 & -0.11 & 0.24 & 0.57 & 0.16 \end{bmatrix}$

$\hat{x}= \begin{pmatrix}A^{T}A\end{pmatrix}^{-1}A^{T}\vec{b} $

$\hat{x}= \begin{bmatrix}3.69 \\\\ 
9.08 \\\\ 
4.62 \\\\ 
-17.43 \\\\ 
5.39 \\\\ 
4.76 \\\\ 
24.16 \end{bmatrix}$

$\hat{x}$ above is also referred to as weights of the model, trained using the random sample we choose, the linear model that predicts the miles per gallon is given by the equation below. Note the last term here is the bias term.

 MPG = 3.69 * Cylinders + 9.08 * Displacement	+ 4.62 * Horsepower - 17.43 *	Weight + 5.39 * Acceleration	+ 4.76 * ModelYear + 24.16

 When predicting Miles per gallon, the same scaling function applied during estimating the weights should be applied before computing the prediction. and the above equation represents a line in the 6 dimensional hyperplane that best fits our data unconstrained from passing through origin courtesy the bias term.

### Conclusion

For overdetermined systems (more equations than unknowns) or underdetermined systems (more unknowns than equations), the pseudoinverse can be computed relatively easily when the coefficient matrix has full rank, that is, when all columns (for underdetermined) or all rows (for overdetermined) are linearly independent. In such cases, we can find an approximate solution using the least squares method, which minimizes the error measured as the sum of squared differences between entries in $A\vec{x}$ and $\vec{b}$.

However, when dealing with rank-deficient systems (where some rows or columns are linear combinations of others), computing the pseudoinverse required for least squares method becomes more complex. These systems may have infinitely many solutions (underdetermined case) or no exact solution (overdetermined case) as the coefficient matrix is Singular. For such scenarios, we need to factorize the coefficient matrix using Singular Value Decomposition (SVD), which decomposes the matrix into three components: $A=U \Sigma V^{T}$ where $U$ and $V$ are orthogonal matrices and $\Sigma$ is a diagonal matrix of singular values.SVD provides a robust framework for computing the pseudoinverse even when the matrix is rank-deficient, and this powerful technique will be the focus of our next part.











  
  
















