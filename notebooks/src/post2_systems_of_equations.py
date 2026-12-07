# %% [markdown]
# # 2. Solving Systems of Linear Equations
# Gauss-Jordan elimination seen as geometry. The coefficient matrix A is a transformed ("alien")
# coordinate plane whose basis vectors are A's columns. Each row operation is itself a matrix E,
# so applying it to the plane moves the grid one step closer to the ordinary plane. The right-hand
# side b is exactly where the solution vector x lands in the current plane (b = A x), so as the
# grid straightens out to the identity, b slides onto the solution.
#
# System:  x + 3y = 15,  3x + 12y = 3   →   solution x = 57, y = -14

# %% helper
A_SYS = np.array([[1.0, 3.0], [3.0, 12.0]])
B_SYS = np.array([15.0, 3.0])
X_SOL = np.linalg.solve(A_SYS, B_SYS)            # (57, -14)


class SystemPlane(EliminationScene):
    """The post's system on a zoomed-out plane (1 unit = 0.11) so the solution (57, -14) fits."""
    A = A_SYS
    X = X_SOL
    UNIT = 0.11
    GRID = 5
    BASIS = 2


# %% still AlienCoordinatePlane
class AlienCoordinatePlane(SystemPlane):
    """The plane transformed by A: basis vectors (1,3) and (3,12). The vector b = (15,3) is where the
    solution (57,-14) lands, i.e. 57 steps of (1,3) plus -14 steps of (3,12) (post image: LinearEquationsStep1)."""

    def construct(self):
        s = self.BASIS
        self.add_vector(self.p(s, 0), color=GREEN)
        self.add_vector(self.p(0, s), color=RED)
        sq = Polygon(self.p(0, 0), self.p(s, 0), self.p(s, s), self.p(0, s), color=YELLOW, fill_opacity=0.35, stroke_width=2)
        self.add_transformable_mobject(sq)
        self.add(sq)
        self.apply_matrix(A_SYS, run_time=0.01)
        b = Arrow(ORIGIN, self.p(*B_SYS), buff=0, color=ORANGE, stroke_width=6,
                  max_tip_length_to_length_ratio=0.15).set_z_index(8)  # b as a vector, as in the video
        self.add(b)
        self.add(caption(rf"A = {mat(A_SYS)}\quad \det A = 3").to_corner(UL))
        self.add(text_caption(r"columns of $A$ are the alien basis vectors $(1,3)$ and $(3,12)$", 28).to_corner(DL))
        self.add(caption(r"\vec{b}=(15,3)", color=ORANGE, font_size=30).next_to(b.get_end(), RIGHT, buff=0.15))
        self.add(text_caption(r"in this plane, $57$ steps of $(1,3)$ and $-14$ of $(3,12)$ reach $\vec b$", 28).to_corner(UR))


# %% scene GaussJordanElimination
class GaussJordanElimination(SystemPlane):
    """Each row operation applied to the plane; b rides along to the solution (post video: System_Equations)."""
    TITLE = r"Gauss-Jordan elimination, visually"
    SUBTITLE = r"every row operation straightens the alien plane a little more"
    # the post's seven steps, one beat each: odd steps write the row operation into the matrix,
    # even steps show the result (and move the plane), step 7 names the final form
    STEPS = [
        (np.array([[1, 0], [0, 1 / 3]]), r"Step 1: divide $R_2$ by 3", r"Step 2: the new $R_2$", r"R_2 \div 3", 1),
        (np.array([[1, 0], [-1, 1]]), r"Step 3: subtract $R_1$ from $R_2$", (r"Step 4: Row Echelon Form", ORANGE),
         r"R_2 - R_1", 1),
        (np.array([[1, -3], [0, 1]]), r"Step 5: subtract $3R_2$ from $R_1$", r"Step 6: $y$ eliminated from $R_1$",
         r"R_1 - 3R_2", 0),
    ]
    FINAL_LABEL = (r"Step 7: Reduced Row Echelon Form", ORANGE)
    DONE = r"identity plane: $\vec b$ is the solution $x = 57,\ y = -14$"
