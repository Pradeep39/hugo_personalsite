---
title: "2. Solving Systems of Linear Equations"
date: 2025-12-25
description: "Solve systems of linear equations with matrices: elimination, the geometry of intersecting lines and planes, and why AI depends on them."
menu:
  sidebar:
    name: 2. Solving Systems of Linear Equations
    identifier: systems-of-linear-equations
    parent: linalg
    weight: 14
tags: ["Linear Algebra", "Math for AI", "Linear Equations", "Gaussian Elimination"]
categories: ["Math for AI"]
images: ["hero.png"]
---
### Introduction
Solving linear equations sits at the core of many AI methods because a wide range of learning and inference problems can be reduced to linear algebraic formulations. In optimization, which underpins nearly all machine learning training processes, linear systems arise when computing search directions or updating parameters. During machine learning model training, especially in areas like deep learning, linear algebra operations are repeatedly applied at massive scale. While gradient descent itself relies on matrix-vector multiplications that we gained an intuition on in the previous post, more advanced training strategies and model analyses often require solving linear systems to stabilize training, analyze convergence, or perform model compression and approximation. Overall, the ability to solve linear equations efficiently enables AI systems to scale, learn from large datasets, and perform reliable computations, making linear equation solvers a foundational tool in modern artificial intelligence.

### Solving for Simple Systems of Equations

Consider the below system of equations

$$\begin{cases} x + 3y &= 15 \\\\ 3x + 12y &= 3 \end{cases}$$

Step 1: Divide the second equation by its coefficient of x. To preserve equality, you divide both sides by the same value.
$$\begin{cases} x + 3y &= 15 \\\\ (3x + 12y)/3 &= 3/3 \end{cases}$$

Step 2 : After dividing the second equation by its coefficient of x we arrive at the below system 
$$\begin{cases} x + 3y &= 15 \\\\ x + 4y &= 1 \end{cases}$$

Step 3: Subtract 1st equation from second equation
$$\begin{cases} x + 3y &= 15 \\\\ x + 4y - x - 3y &= 1 - 15 \end{cases}$$

Step 4: After subtracting x cancels out and we end up solving for y=-14. Note that for clarity I will keep the eliminated coefficient of x as 0
$$\begin{cases} x + 3y &= 15 \\\\ 0x + y &= -14 \end{cases}$$

Step 5: Finally you can multiply equation 2 by 3 and then subtract it from equation 1 as below 
$$\begin{cases} x + 3y &= 15 \\\\ 0x + y &= -14 \end{cases}$$

Step 6: At this step, we can eliminate the y terms to get closer to a solution
$$\begin{cases} x + 3y -3y &= 15+42 \\\\ 0x + y &= -14 \end{cases}$$

Step 7: Solution
$$\begin{cases} x + 0y &= 57 \\\\ 0x + y &= -14 \end{cases}$$

Final Solution in simplified form:
$$\begin{cases} x &= 57 \\\\ y &= -14 \end{cases}$$

if you would have followed the same steps as above, Congratulations!! Inadvertently, you have used the famous Gaussian elimination method, a systematic algorithm for solving systems of linear equations by transforming their augmented matrix into row echelon form using elementary row operations, making it easy to find the solution through back-substitution. Well that was quite a mouthfull, but lets break it down.

### Gaussian and Gauss-Jordan Elimination Methods
Representing the same steps using an augmented matrix that adds the right-hand-side values as an additional last column sets the stage for elimination. We map the same steps one-on-one below

$$\small\text{Step 1 :}$$ $$\begin{bmatrix}\begin{array}{cc|c} 1  &  3 & 15 \\\\ 3/3 & 12/3 & 3/3\end{array}\end{bmatrix}  \longmapsto \begin{cases} x + 3y &= 15 \\\\ (3x + 12y)/3 &= 3/3 \end{cases}$$

$$\small\text{Step 2 :}$$ $$\begin{bmatrix}\begin{array}{cc|c} 1 & 3 & 15 \\\\ 1 & 4 & 1\end{array}\end{bmatrix} \longmapsto \begin{cases} x + 3y &= 15 \\\\ x + 4y &= 1 \end{cases}$$

$$\small\text{Step 3 :}$$ $$\begin{bmatrix}\begin{array}{cc|c}1 & 3 & 15 \\\\ 1-1 & 4-3 & 1-15\end{array}\end{bmatrix} \longmapsto \begin{cases} x + 3y &= 15 \\\\ x + 4y - x - 3y &= 1 - 15 \end{cases}$$

$$\small\color{orange}\text{Step 4 : Row Echelon Form}$$ $$\color{orange}\begin{bmatrix}\begin{array}{cc|c}1 & 3 & 15 \\\\ 0 & 1 &  -14\end{array}\end{bmatrix} \longmapsto \begin{cases} x + 3y &= 15 \\\\ 0x + y &= -14 \end{cases}$$

$$\small\text{Step 5 :}$$ $$\begin{bmatrix}\begin{array}{cc|c}1 & 3-3 & 15+42 \\\\ 0 & 1 & -14\end{array}\end{bmatrix} \longmapsto \begin{cases} x + 3y &= 15 \\\\ 0x + y &= -14 \end{cases}$$

$$\small\text{Step 6 :}$$ $$ \begin{bmatrix}\begin{array}{cc|c}1 & 0 & 57 \\\\ 0 & 1 & -14\end{array}\end{bmatrix} \longmapsto \begin{cases} x + 3y -3y &= 15+42 \\\\ 0x + y &= -14 \end{cases}$$

$$\small\color{orange}\text{Step 7 : Reduced Row Echelon Form}$$ $$ \color{orange}\begin{bmatrix}\begin{array}{cc|c}1 & 0 & 57 \\\\ 0 & 1 & -14\end{array}\end{bmatrix} \longmapsto \begin{cases} x + 0y &= 57 \\\\ 0x + y &= -14 \end{cases}$$

$$\small\color{green}\text{Final Solution in simplified form: }$$ $$\color{green}\begin{cases} x &= 57 \\\\ y &= -14 \end{cases}$$

The above representation of steps is essentially Gaussian elimination, or the more refined Gauss-Jordan elimination. At Step 4, you have unknowingly realized the Row Echelon form, where all the elements below the diagonal (pivots) are 0. This is where Gaussian elimination stops and resorts to back substitution. The more refined Gauss-Jordan elimination continues to Step 6 and yields the Reduced Row Echelon form, where elements above and below the diagonal are 0, indicating an identity coefficient matrix and a solution for all square coefficient matrices.

### A visual intuition for Gaussian / Gauss-Jordan Elimination

Using the same system of equations we saw earlier, ignoring the right side values, we can express the square coefficient matrix as below.

$$\text{A = }\begin{bmatrix}1 & 3 \\\\ 3 & 12\end{bmatrix}$$

This matrix represents an alien coordinate plane with basis vectors (1, 3) and (3, 12). If you pay close attention, this relates to the transformation effect of a matrix on a coordinate plane and the basis vectors (1, 0) and (0, 1). Below is the familiar transformation that a matrix represents, as discussed in our earlier post. This transformation is induced by the original coefficient matrix of our system above.

![System of equation in alien co-ordinate plane](/mysite/public/files/linalg/LinearEquationsStep1_v2.png)

The Gaussian elimination method starts in the above alien coordinate plane and gradually proceeds by shifting the basis vectors closer to (1, 0) and (0, 1). When it shifts the basis vector on the x-axis to (1, 0), we reach Row Echelon Form (REF). When it shifts the basis vector on the y-axis to (0, 1) as well, we reach the Reduced Row Echelon Form (RREF) and our familiar coordinate system defined by the basis vectors (1, 0) and (0, 1). 

Note that the determinant of the coefficient matrix starts at 3, which means the area of the transformed unit square in the first alien coordinate systems is scaled 3 times. As we step through Gauss-Jordan elimination, the absolute value of the determinant descends and eventually reaches 1 in the reduced row-echelon form.

This is the essence of the Gaussian and/or Gauss-Jordan elimination method!!! See this play out below.

<video src="/mysite/public/files/linalg/System_Equations_v2.mp4" width="100%" height=auto controls autoplay muted playsinline loop></video>

### Determinant as an indicator of Singularity and Non-Singularity

In the original system of equations we used, The determinant of the coefficient matrix is 3. This non-zero determinant value indicates that there exists an alien co-ordinate plane where the right side values of the system represent the solution. Hence We can infer that when a determinant is non-zero the system of equations exhibits non-singularity or in simpler terms there exists a unique solution. This intuitively implies that the lines represented by the two equations intersect at a single point on our coordinate plane defined by basis vectors (0,1) and (1,0). This point on the plane is evidently (-57, 14).

Consider the system of equations whose coefficient matrix has determinant 0. In this case, there is no alien coordinate plane that we can use to jump onto the Gaussian elimination freeway. Hence, such systems are often called singular systems with infinitely many solutions or no solutions.  

$$\begin{cases} 2x + y &= 5 \\\\ 4x + 2y &= 10 \end{cases}$$

$$\text{det }\begin{bmatrix}2 & 1 \\\\ 4 & 2\end{bmatrix}\text{ = 0}$$

In the above system of equations, there are infinetely many solutions. Evidence can be found by observing that both equations represent the same line. If you have a system of equations that represents two parallel lines like below, then you get zero solutions.

$$\begin{cases} 2x - y &= 3 \\\\ 4x - 2y &= 10 \end{cases}$$

### Conclusion
We’ll end here with a sense of accomplishment, as we’ve inadvertently sped down the Gaussian elimination freeway, skipping past the Row Echelon or the Gaussian exit, arriving directly at our destination via the Reduced Row Echelon, or the Gauss-Jordan exit. Taking the earlier Gaussian exit would have sent us a little farther along the back-substitution service road before reaching the same destination. An intuitive understanding of how the determinant signals singularity or non-singularity is the perfect icing on the cake. Applications in higher dimensions, and a deeper discussion of how matrix rank encodes information density, deserve a deeper dive. See you in the next one.
























  
  
















