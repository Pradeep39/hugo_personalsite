# %% [markdown]
# # 6. Eigenvalues, Eigenvectors and the Singular Value Decomposition
# Animations for the draft post. A = [[2,1],[1,2]] for the eigen scenes (eigenvectors (1,1), λ=3 and
# (1,-1), λ=1); a non-symmetric A = [[4,1],[0,3]] for the SVD scenes; and a rank-k
# reconstruction of the Raspberry Pi 5 photo from the private cloud series.


# %% helper
A_SYM = np.array([[2.0, 1.0], [1.0, 2.0]])          # eigenvectors (1,1) λ=3 and (1,-1) λ=1
A_GEN = np.array([[4.0, 1.0], [0.0, 3.0]])          # non-symmetric, det 12 > 0; whole numbers: σ = 3√2, 2√2
A_POW = np.array([[1.2, 0.6], [0.4, 0.9]])          # distinct |λ| for the power method


def proper_svd(A):
    """SVD with U and V proper rotations (det +1); σ2 keeps the sign of det A."""
    U, s, Vt = np.linalg.svd(A)
    V = Vt.T
    if np.linalg.det(V) < 0:
        V[:, 1] *= -1
        s = s.copy()
        s[1] *= -1
    if np.linalg.det(U) < 0:
        U[:, 1] *= -1
        s = s.copy()
        s[1] *= -1
    if U[0, 0] < 0:
        # flipping both U and V leaves U Σ Vᵀ unchanged; pick u₁ pointing right (smaller rotations)
        U, V = -U, -V
    assert np.allclose(U @ np.diag(s) @ V.T, A)
    return U, s, V


# %% scene EigenvectorsStayOnTheirLine
class EigenvectorsStayOnTheirLine(LTScene):
    def __init__(self, **kwargs):
        LinearTransformationScene.__init__(self, show_coordinates=True, leave_ghost_vectors=True, **kwargs)

    def construct(self):
        title_card(self, r"Directions that stay on their line", r"$A\vec v = \lambda \vec v$")
        title = caption(r"A=\begin{bmatrix}2&1\\1&2\end{bmatrix}").to_corner(UL)
        self.add(title)
        lines = VGroup(
            DashedLine(4 * np.array([-1, -1, 0]), 4 * np.array([1, 1, 0]), color=YELLOW, stroke_width=3),
            DashedLine(4 * np.array([-1, 1, 0]), 4 * np.array([1, -1, 0]), color=PURPLE_B, stroke_width=3),
        )
        self.play(Create(lines))
        v1 = self.add_vector([1, 1], color=YELLOW)
        v2 = self.add_vector([1, -1], color=PURPLE_B)
        w = self.add_vector([-0.5, 1], color=BLUE)
        wline = DashedLine(4 * np.array([0.5, -1, 0]), 4 * np.array([-0.5, 1, 0]), color=BLUE, stroke_width=2, stroke_opacity=0.6)
        self.play(Create(wline))
        self.wait(0.5)
        self.apply_matrix(A_SYM)
        self.wait(0.3)
        l1 = caption(r"A\vec{v}_1 = 3\,\vec{v}_1", color=YELLOW).next_to(np.array([3, 3, 0]), LEFT).shift(DOWN * 0.3)
        l2 = caption(r"A\vec{v}_2 = 1\,\vec{v}_2", color=PURPLE_B).move_to(np.array([2.6, -1.6, 0]))
        l3 = caption(r"A\vec{w}\ \text{left its line}", color=BLUE).move_to(np.array([-3.4, 1.2, 0]))
        self.play(FadeIn(l1), FadeIn(l2), FadeIn(l3))
        self.wait(2)


# %% still ShearOneEigenvector
class ShearOneEigenvector(Scene):
    """The shear [[1,1],[0,1]] on the unit square: (x, y) -> (x + y, y). The square becomes a parallelogram
    standing on the x-axis; only (1,0) stays on its line, so there is a single eigenvector line
    (post image: EIG_Shear.png)."""

    def construct(self):
        u = 2.3
        plane = NumberPlane(x_range=[-0.4, 2.4, 1], y_range=[-0.6, 1.5, 1], x_length=2.8 * u, y_length=2.1 * u,
                            background_line_style={"stroke_opacity": 0.35}).shift(RIGHT * 2.3)
        P = lambda x, y: plane.c2p(x, y)
        self.add(plane)
        square = DashedVMobject(Polygon(P(0, 0), P(1, 0), P(1, 1), P(0, 1), color=WHITE, stroke_width=3), num_dashes=40)
        sheared = Polygon(P(0, 0), P(1, 0), P(2, 1), P(1, 1), color=TEAL, fill_opacity=0.35, stroke_width=4)
        e1 = Arrow(P(0, 0), P(1, 0), buff=0, color=YELLOW, stroke_width=8, max_tip_length_to_length_ratio=0.18).set_z_index(5)
        e2 = DashedVMobject(Arrow(P(0, 0), P(0, 1), buff=0, color=RED, stroke_width=4, max_tip_length_to_length_ratio=0.18),
                            num_dashes=10)
        e2s = Arrow(P(0, 0), P(1, 1), buff=0, color=RED, stroke_width=6, max_tip_length_to_length_ratio=0.15).set_z_index(5)
        xline = Line(P(-0.5, 0), P(2.5, 0), color=YELLOW, stroke_width=3, stroke_opacity=0.6)
        self.add(xline, square, sheared, e2, e2s, e1)
        self.add(MathTex(r"(1,0)\ \text{stays on its line}", color=YELLOW, font_size=30).next_to(P(0.5, 0), DOWN, buff=0.2).shift(RIGHT * 0.55))
        self.add(MathTex(r"(0,1) \to (1,1)", color=RED, font_size=30).next_to(P(1, 1), UP, buff=0.15))
        left = VGroup(
            MathTex(r"S = \begin{bmatrix}1 & 1\\ 0 & 1\end{bmatrix}", font_size=38),
            MathTex(r"(x,\ y) \mapsto (x + y,\ y)", font_size=32),
            Tex(r"the unit square (dashed) becomes", font_size=28, color=GREY_B),
            Tex(r"a parallelogram on the $x$-axis", font_size=28, color=GREY_B),
            Tex(r"one eigenvector line: $(1,0)$, $\lambda = 1$", font_size=30, color=YELLOW),
        ).arrange(DOWN, aligned_edge=LEFT, buff=0.3).to_edge(LEFT, buff=0.5)
        left[3].shift(UP * 0.18)  # the two grey lines read as one sentence
        self.add(left)


# %% scene Diagonalization
class Diagonalization(LTScene):
    """A = P Λ P^-1 made visible: first A acts directly (its result is kept as a ghost), then the same
    move is rebuilt from three simple ones: rotate the eigenvectors onto the axes, stretch each axis by
    its eigenvalue, rotate back. P is the rotation whose columns are the unit eigenvectors (1,1)/√2 and
    (-1,1)/√2, so P^-1 = P^T and both coordinate changes are genuine rotations (post: EIG_Diagonalization)."""

    def __init__(self, **kwargs):
        LinearTransformationScene.__init__(self, show_coordinates=True, leave_ghost_vectors=False, **kwargs)

    def construct(self):
        title_card(self, r"Change basis, stretch, change back", r"three simple moves that add up to $A$")
        A = A_SYM
        P = np.array([[1, -1], [1, 1]]) / np.sqrt(2)      # rotation by 45°: columns are the eigenvectors
        L = np.diag([3.0, 1.0])

        circle = Circle(radius=1, color=TEAL, stroke_width=3)
        self.add_transformable_mobject(circle)
        self.add(circle)
        v1 = self.add_vector(P[:, 0], color=YELLOW)
        v2 = self.add_vector(P[:, 1], color=PURPLE_B)
        key = MathTex(r"\text{eigenvectors: }", r"\lambda_1 = 3", r"\quad", r"\lambda_2 = 1", font_size=30)
        key[1].set_color(YELLOW); key[3].set_color(PURPLE_B)
        key.add_background_rectangle(opacity=0.85, buff=0.12)
        key.to_corner(DL)
        self.play(FadeIn(key))

        # 1. A on its own; keep where the circle lands as a dashed target
        head = caption(rf"A = {mat(A)}", font_size=34).to_corner(UL)
        self.play(FadeIn(head))
        self.apply_matrix(A, run_time=2.5)
        ghost = DashedVMobject(circle.copy().set_stroke(WHITE, 3), num_dashes=48).set_z_index(3)
        note = caption(r"\text{what } A \text{ does: keep this outline}", font_size=30).to_corner(UR)
        self.play(FadeIn(ghost), FadeIn(note))
        self.wait(1.2)
        rew = caption(r"\text{rewind}", font_size=30).to_corner(UR)
        self.play(ReplacementTransform(note, rew), run_time=0.4)
        self.apply_matrix(np.linalg.inv(A), run_time=1.2)

        # 2. the same move as P Λ P^{-1}, read right to left; the active factor lights up
        formula = MathTex("A", "=", "P", r"\,\Lambda\,", "P^{-1}", font_size=48)
        formula.add_background_rectangle(opacity=0.85, buff=0.15)
        formula.to_corner(UL)
        gloss = caption(r"\Lambda \text{ (capital lambda)} = \begin{bmatrix}\lambda_1 & 0\\ 0 & \lambda_2\end{bmatrix}"
                        r" = \begin{bmatrix}3 & 0\\ 0 & 1\end{bmatrix}", font_size=30)
        gloss.next_to(formula, DOWN, aligned_edge=LEFT, buff=0.2)
        # P and P^-1 written out as in the post: the 1/√2 sits in every entry (unit-length eigenvector columns)
        h = r"\tfrac{1}{\sqrt{2}}"
        glossP = caption(rf"P = \begin{{bmatrix}}{h} & -{h}\\ {h} & {h}\end{{bmatrix}}", font_size=30)
        glossP.next_to(gloss, DOWN, aligned_edge=LEFT, buff=0.15)
        glossPi = caption(rf"P^{{-1}} = P^{{\mathsf T}} = \begin{{bmatrix}}{h} & {h}\\ -{h} & {h}\end{{bmatrix}}", font_size=30)
        glossPi.next_to(glossP, DOWN, aligned_edge=LEFT, buff=0.15)
        self.play(FadeOut(rew), ReplacementTransform(head, formula), FadeIn(gloss), FadeIn(glossP), FadeIn(glossPi))
        self.wait(1.5)
        steps = [
            (4, P.T, -PI / 4, r"\text{1. } P^{-1} \text{ rotates the eigenvectors onto the axes}"),
            (3, L, 0, r"\text{2. } \Lambda \text{ stretches } x \text{ by } 3,\ y \text{ by } 1"),
            (2, P, PI / 4, r"\text{3. } P \text{ rotates back}"),
        ]
        cap = None
        for idx, M, arc, tex in steps:
            new = caption(tex, font_size=30).to_corner(UR)
            self.play(*( [FadeOut(cap)] if cap else []), FadeIn(new),
                      formula[1:].animate.set_color(WHITE), run_time=0.4)
            self.play(formula[idx + 1].animate.set_color(YELLOW), run_time=0.4)  # +1: background rectangle
            cap = new
            self.apply_matrix(M, path_arc=arc, run_time=2.2)
            self.wait(0.8)
        same = caption(r"\text{lands on } A\text{'s outline: } P\,\Lambda\,P^{-1} = A", font_size=30, color=YELLOW)
        same.next_to(cap, DOWN, aligned_edge=RIGHT, buff=0.2)
        self.play(formula[1:].animate.set_color(WHITE), Indicate(ghost, color=YELLOW, scale_factor=1.03), FadeIn(same))
        self.wait(2.5)


# %% scene PowerIteration
class PowerIteration(Scene):
    """The power method on the post's A = [[2,1],[1,2]]: split x into its eigen-components; each A
    triples the v1 part and leaves the v2 part, so after rescaling to length 1 the direction settles on
    v1. That is what A^k x / ||A^k x|| -> v1 says (post: EIG_PowerIteration)."""

    def construct(self):
        title_card(self, r"Apply $A$ again and again", r"why every vector swings towards the dominant eigenvector")
        A = A_SYM
        u = 1.45  # scene units per plane unit
        plane = NumberPlane(x_range=[-2, 3.5, 1], y_range=[-1.5, 3.5, 1], x_length=5.5 * u, y_length=5 * u,
                            background_line_style={"stroke_opacity": 0.35}).to_edge(RIGHT, buff=0.3)
        P = lambda v: plane.c2p(*v)
        self.add(plane)
        v1, v2 = np.array([1.0, 1.0]) / np.sqrt(2), np.array([-1.0, 1.0]) / np.sqrt(2)
        l1 = DashedLine(P(-2.1 * v1), P(4.9 * v1), color=YELLOW, stroke_width=3)
        l2 = DashedLine(P(-1.4 * v2), P(2.6 * v2), color=PURPLE_B, stroke_width=3)
        t1 = MathTex(r"\vec v_1,\ \lambda_1 = 3", color=YELLOW, font_size=30).next_to(P(4.6 * v1), LEFT, buff=0.15)
        t2 = MathTex(r"\vec v_2,\ \lambda_2 = 1", color=PURPLE_B, font_size=30).next_to(P(2.5 * v2), RIGHT, buff=0.15)
        mtx = MathTex(rf"A = {mat(A)}", font_size=36).to_corner(UL, buff=0.5)
        self.play(FadeIn(mtx), Create(l1), Create(l2), FadeIn(t1), FadeIn(t2))

        x = np.array([1.0, -0.45]); x /= np.linalg.norm(x)
        c1, c2 = x @ v1, x @ v2

        def parts(c1, c2):
            a = c1 * v1
            g = VGroup(Arrow(P((0, 0)), P(a), buff=0, color=YELLOW, stroke_width=5, max_tip_length_to_length_ratio=0.2),
                       Arrow(P(a), P(a + c2 * v2), buff=0, color=PURPLE_B, stroke_width=5, max_tip_length_to_length_ratio=0.2),
                       Arrow(P((0, 0)), P(a + c2 * v2), buff=0, color=WHITE, stroke_width=7, max_tip_length_to_length_ratio=0.14))
            for m in g:
                m.set_z_index(5)
            g[2].set_z_index(6)
            return g

        def angle(c1, c2):
            return abs(np.degrees(np.arctan2(c2, c1)))

        vec = parts(c1, c2)
        lx = MathTex(r"\vec x", font_size=34).next_to(vec[2].get_end(), DOWN, buff=0.12)
        self.play(GrowArrow(vec[2]), FadeIn(lx))
        split = MathTex(r"\vec x = c_1\vec v_1 + c_2\vec v_2", font_size=34).next_to(mtx, DOWN, aligned_edge=LEFT, buff=0.4)
        split[0][3:7].set_color(YELLOW); split[0][8:12].set_color(PURPLE_B)
        self.play(FadeIn(split), GrowArrow(vec[0]), GrowArrow(vec[1]), FadeOut(lx))
        self.wait(1.0)

        rule = MathTex(r"A^k\vec x = 3^k c_1\vec v_1 + 1^k c_2\vec v_2", font_size=34).next_to(split, DOWN, aligned_edge=LEFT, buff=0.3)
        rule[0][4:11].set_color(YELLOW); rule[0][12:19].set_color(PURPLE_B)
        self.play(FadeIn(rule))

        def readout(k, c1, c2):
            g = VGroup(MathTex(rf"k = {k}", font_size=36),
                       MathTex(rf"\text{{yellow}} \times 3^{{{k}}} = \times {3 ** k},\quad \text{{purple}} \times 1",
                               font_size=30),
                       MathTex(rf"\text{{angle to }} \vec v_1 = {angle(c1, c2):.1f}^\circ", font_size=30))
            g.arrange(DOWN, aligned_edge=LEFT, buff=0.18).next_to(rule, DOWN, aligned_edge=LEFT, buff=0.45)
            return g

        info = readout(0, c1, c2)
        self.play(FadeIn(info))
        self.wait(0.6)
        beat = None
        for k in range(1, 6):
            # apply A: the v1 part triples, the v2 part stays
            b1 = Tex(r"apply $A$: yellow $\times 3$, purple $\times 1$", font_size=30).to_corner(DL, buff=0.5)
            self.play(*([FadeOut(beat)] if beat else []), FadeIn(b1), run_time=0.4)
            c1, c2 = 3 * c1, c2
            self.play(Transform(vec, parts(c1, c2)), run_time=1.2)
            # rescale to length 1 (the division by the length): same direction, back on screen
            b2 = Tex(r"divide by its length: same direction", font_size=30).move_to(b1, aligned_edge=LEFT)
            self.play(ReplacementTransform(b1, b2), run_time=0.4)
            n = np.hypot(c1, c2)
            c1, c2 = c1 / n, c2 / n
            ghost = vec[2].copy().set_opacity(0.14).set_stroke(width=3).set_z_index(2)
            self.add(ghost)
            self.play(Transform(vec, parts(c1, c2)), Transform(info, readout(k, c1, c2)), run_time=1.0)
            beat = b2
            self.wait(0.5)
        self.play(FadeOut(beat))
        final = MathTex(r"\frac{A^k\vec x}{\lVert A^k\vec x\rVert}\ \longrightarrow\ \vec v_1", font_size=40, color=YELLOW)
        words = Tex(r"apply $A$ $k$ times, rescale to length 1:\\the direction settles on $\vec v_1$, the eigenvector\\with the largest $|\lambda|$",
                    font_size=28)
        VGroup(final, words).arrange(DOWN, aligned_edge=LEFT, buff=0.25).next_to(info, DOWN, aligned_edge=LEFT, buff=0.5)
        self.play(Write(final), FadeIn(words), Indicate(l1, color=YELLOW, scale_factor=1.0))
        self.wait(3)


# %% scene SVDCircleToEllipse
class SVDCircleToEllipse(LTScene):
    def __init__(self, **kwargs):
        LinearTransformationScene.__init__(self, show_coordinates=True, show_basis_vectors=False, leave_ghost_vectors=True, **kwargs)

    def construct(self):
        title_card(self, r"Every matrix turns circles into ellipses", r"perpendicular $\vec v$'s land on perpendicular axes")
        U, s, V = proper_svd(A_GEN)
        title = caption(r"A=\begin{bmatrix}4&1\\0&3\end{bmatrix}").to_corner(UL)
        self.add(title)
        circle = Circle(radius=1, color=TEAL, stroke_width=4)
        self.add_transformable_mobject(circle)
        self.play(Create(circle))
        v1 = self.add_vector(V[:, 0], color=YELLOW)
        v2 = self.add_vector(V[:, 1], color=PURPLE_B)
        # the ellipse (semi-axes 4.24 and 2.83, tilted up to the right) leaves the right edge and the
        # bottom-right corner free: short right-aligned lines there, so nothing covers the ellipse
        lv = caption(r"\vec{v}_1 \perp \vec{v}_2", font_size=30).to_corner(UR)
        self.play(FadeIn(lv))
        self.wait(0.6)
        self.apply_matrix(A_GEN)
        lines = [r"A\vec{v}_1=\sigma_1\vec{u}_1", r"A\vec{v}_2=\sigma_2\vec{u}_2"]
        prev, shown = lv, []
        for tex in lines:
            m = caption(tex, font_size=30).next_to(prev, DOWN, aligned_edge=RIGHT, buff=0.15)
            shown.append(m)
            prev = m
        # bottom right, in reading order: the singular values, then the two-line note
        n2 = caption(r"\text{its axes are perpendicular}", font_size=26).to_corner(DR)
        n1 = caption(r"\text{the unit circle becomes an ellipse;}", font_size=26).next_to(n2, UP, aligned_edge=RIGHT, buff=0.1)
        # two short lines: one wide line would cross the ellipse's lower-right arc
        sv2 = caption(rf"\sigma_2=2\sqrt2\approx{abs(s[1]):.2f}", font_size=30).next_to(n1, UP, aligned_edge=RIGHT, buff=0.25)
        sv1 = caption(rf"\sigma_1=3\sqrt2\approx{abs(s[0]):.2f}", font_size=30).next_to(sv2, UP, aligned_edge=RIGHT, buff=0.12)
        shown += [sv1, sv2]
        self.play(*[FadeIn(m) for m in shown])
        self.play(FadeIn(n2), FadeIn(n1))
        self.wait(2)


# %% scene SVDRotateStretchRotate
class SVDRotateStretchRotate(LTScene):
    def __init__(self, **kwargs):
        LinearTransformationScene.__init__(self, show_coordinates=True, leave_ghost_vectors=False, **kwargs)

    def construct(self):
        title_card(self, r"Rotate, stretch, rotate", r"$A = U\,\Sigma\,V^{\mathsf T}$")
        U, s, V = proper_svd(A_GEN)
        title = caption(r"A = U\,\Sigma\,V^{\mathsf T}").to_corner(UL)
        self.add(title)
        self.add_unit_square()
        circle = Circle(radius=1, color=TEAL, stroke_width=3)
        self.add_transformable_mobject(circle)
        self.add(circle)
        self.add_vector(V[:, 0], color=YELLOW)
        self.add_vector(V[:, 1], color=PURPLE_B)
        self.wait(0.6)
        angV = np.degrees(np.arctan2(V[1, 0], V[0, 0]))
        angU = np.degrees(np.arctan2(U[1, 0], U[0, 0]))
        steps = [
            (V.T, rf"\text{{1. }} V^{{\mathsf T}}:\ \text{{rotate by }} {-angV:.0f}^\circ"),
            (np.diag(s), rf"\text{{2. }} \Sigma:\ \text{{stretch by }} \sigma_1={s[0]:.2f},\ \sigma_2={s[1]:.2f}"),
            (U, rf"\text{{3. }} U:\ \text{{rotate by }} {angU:.0f}^\circ"),
        ]
        cap = None
        for M, tex in steps:
            # bottom right: clear of the stretched square and the ellipse at every step
            new = caption(tex, font_size=30).to_corner(DR)
            self.play(FadeOut(cap) if cap else Wait(0.01), FadeIn(new), run_time=0.5)
            cap = new
            self.apply_matrix(M)
            self.wait(0.5)
        done = caption(r"\text{rotate}\cdot\text{stretch}\cdot\text{rotate} = A", font_size=30).next_to(title, DOWN, aligned_edge=LEFT, buff=0.2)
        self.play(FadeIn(done))
        self.wait(1.5)


# %% scene LowRankApproximation
class LowRankApproximation(Scene):
    PHOTO = "/Users/pradeepreddy/pradeepr.cloud/assets/images/content/pi5_assembly.jpg"

    def construct(self):
        title_card(self, r"Keep the big stretches", r"a photo rebuilt from its first $k$ singular layers")
        from PIL import Image
        img = Image.open(self.PHOTO).convert("L")
        w, h = img.size
        H = 240
        img = img.resize((int(w * H / h), H))
        X = np.asarray(img, dtype=float) / 255.0
        U, s, Vt = np.linalg.svd(X, full_matrices=False)
        energy = np.cumsum(s ** 2) / np.sum(s ** 2)

        def approx(k):
            R = (U[:, :k] * s[:k]) @ Vt[:k]
            return (np.clip(R, 0, 1) * 255).astype(np.uint8)

        def mob(arr):
            m = ImageMobject(arr)
            m.height = 4.6
            return m

        orig = mob((X * 255).astype(np.uint8)).to_edge(LEFT, buff=0.5).shift(DOWN * 0.3)
        cap_o = Tex(f"original ({X.shape[0]}$\\times${X.shape[1]})", font_size=30).next_to(orig, DOWN)
        cur = mob(approx(1)).to_edge(RIGHT, buff=0.5).shift(DOWN * 0.3)
        title = MathTex(r"A \approx \sigma_1\vec{u}_1\vec{v}_1^{\mathsf T} + \dots + \sigma_k\vec{u}_k\vec{v}_k^{\mathsf T}", font_size=40).to_edge(UP)
        self.add(title, orig, cap_o, cur)

        def caption(k):
            store = k * (X.shape[0] + X.shape[1] + 1) / X.size * 100
            return Tex(f"rank $k={k}$ \\quad energy {energy[k - 1] * 100:.1f}\\% \\quad storage {store:.0f}\\%", font_size=30).next_to(cur, DOWN)

        cap = caption(1)
        self.add(cap)
        self.wait(1)
        for k in [2, 3, 5, 8, 12, 20, 30, 50, 80]:
            nxt = mob(approx(k)).move_to(cur)
            ncap = caption(k)
            self.play(FadeIn(nxt), FadeOut(cur), Transform(cap, ncap), run_time=0.6)
            cur = nxt
            self.wait(0.5)
        self.wait(1.5)


# %% helper
# Collaborative filtering on a toy ratings matrix (made up, not MovieLens): 6 users x 8 movies, whole stars,
# half the cells rated. ALS with k = 2 taste factors fits P and Q to the rated cells only; the scene shows the
# factors rounded to one decimal and fills every gap with the dot product of exactly those shown numbers.
CF_USERS = ["Ana", "Ben", "Cai", "Dev", "Eli", "Fay"]
CF_MOVIES = ["Star Wars", "Empire", "Jedi", "Raiders", "Princess Bride", "Toy Story", "Fargo", "Scream"]
CF_R = np.array([  # the users' full tastes; the scene only ever shows the rated cells (CF_MASK)
    [5, 5, 4, 4, 4, 3, 1, 1], [5, 4, 5, 4, 3, 3, 2, 1], [1, 2, 1, 2, 2, 2, 5, 5],
    [4, 4, 4, 4, 4, 3, 4, 3], [4, 5, 4, 5, 4, 4, 2, 1], [2, 1, 2, 2, 3, 2, 5, 4]], float)
CF_MASK = np.array([
    [1, 1, 1, 0, 0, 1, 1, 1], [0, 0, 1, 0, 0, 1, 1, 1], [1, 1, 0, 0, 0, 0, 0, 1],
    [1, 0, 0, 1, 1, 0, 0, 0], [0, 0, 0, 1, 0, 1, 1, 0], [0, 0, 1, 0, 1, 1, 1, 1]], bool)


def cf_als(R, M, k=2, lam=0.3, iters=300, seed=0):
    """Alternating least squares on the rated cells: each step is a small k x k normal-equations solve."""
    rng = np.random.default_rng(seed)
    P, Q = rng.normal(1, 0.1, (R.shape[0], k)), rng.normal(1, 0.1, (R.shape[1], k))
    for _ in range(iters):
        for u in range(R.shape[0]):
            Qu = Q[M[u]]
            P[u] = np.linalg.solve(Qu.T @ Qu + lam * np.eye(k), Qu.T @ R[u, M[u]])
        for i in range(R.shape[1]):
            Pi = P[M[:, i]]
            Q[i] = np.linalg.solve(Pi.T @ Pi + lam * np.eye(k), Pi.T @ R[M[:, i], i])
    return np.round(P, 1), np.round(Q, 1)


# %% scene CollaborativeFiltering
class CollaborativeFiltering(Scene):
    """Sparse ratings R, the two thin factors P and Q^T around it, then every gap filled by a row of P times a
    column of Q^T. Rated cells: solid border; predicted: dashed border, lighter fill (never colour alone)."""
    PITCH, SIDE = 0.62, 0.56
    LO, HI = ManimColor("#17324f"), ManimColor("#9fd0ff")   # one hue, darker -> brighter = 1 -> 5 stars

    def star_color(self, r):
        return interpolate_color(self.LO, self.HI, (min(max(r, 1), 5) - 1) / 4)

    def cell(self, center, value=None, kind="rated"):
        sq = Square(self.SIDE).move_to(center)
        if kind == "gap":
            sq.set_fill(BLACK, 0).set_stroke(GREY_C, 1.5)
            label = MathTex("?", font_size=26, color=GREY_B)
        elif kind == "factor":
            sq.set_fill(GREY_E, 1).set_stroke(GREY_C, 1.5)
            label = MathTex(f"{value:.1f}", font_size=22)
        else:
            col = self.star_color(value)
            dark_text = value >= 3.5
            if kind == "rated":
                sq.set_fill(col, 1).set_stroke(GREY_A, 2)
                label = MathTex(f"{value:.0f}", font_size=28, color=BLACK if dark_text else WHITE)
            else:  # predicted
                sq.set_fill(col, 0.55).set_stroke(width=0)
                border = DashedVMobject(Square(self.SIDE).move_to(center).set_stroke(GREY_A, 2), num_dashes=16)
                label = MathTex(f"{value:.1f}", font_size=22, color=WHITE)
                return VGroup(sq, border, label.move_to(center))
        return VGroup(sq, label.move_to(center))

    def construct(self):
        P, Q = cf_als(CF_R, CF_MASK)
        Rhat = np.clip(P @ Q.T, 1, 5)
        n_u, n_m = CF_R.shape
        pitch = self.PITCH
        origin = np.array([1.2, -1.05, 0])                   # centre of the ratings grid
        x0 = origin[0] - (n_m - 1) * pitch / 2
        y0 = origin[1] + (n_u - 1) * pitch / 2
        pos = lambda u, i: np.array([x0 + i * pitch, y0 - u * pitch, 0])
        p_pos = lambda u, f: np.array([x0 - 0.35 - (2 - f) * pitch, y0 - u * pitch, 0])
        q_pos = lambda f, i: np.array([x0 + i * pitch, y0 + 0.35 + (2 - f) * pitch, 0])

        title_card(self, r"Filling the gaps", r"collaborative filtering: $R \approx P\,Q^{\mathsf T}$")

        # 1. the sparse ratings
        users = VGroup(*[Tex(n, font_size=26).move_to(p_pos(u, 0) + LEFT * 0.75) for u, n in enumerate(CF_USERS)])
        movies = VGroup(*[Tex(n, font_size=22).rotate(40 * DEGREES, about_point=ORIGIN)
                          for n in CF_MOVIES])
        for i, m in enumerate(movies):
            m.move_to(q_pos(0, i) + UP * 0.42, aligned_edge=DL).shift(LEFT * 0.2)
        cells = {}
        for u in range(n_u):
            for i in range(n_m):
                cells[u, i] = self.cell(pos(u, i), CF_R[u, i], "rated") if CF_MASK[u, i] else self.cell(pos(u, i), kind="gap")
        grid = VGroup(*cells.values())
        rlabel = MathTex(r"R", r"\ \text{(users} \times \text{movies)}", font_size=30).next_to(grid, DOWN, buff=0.25)
        side = lambda m: m.next_to(grid, RIGHT, buff=0.4).align_to(grid, DOWN)   # notes beside the grid
        note = side(Tex(r"24 of 48 ratings\\known here.\\[4pt] MovieLens 100K:\\only 5\% of\\$943 \times 1682$",
                        font_size=26, color=GREY_B, tex_environment="flushleft"))
        self.play(FadeIn(users), FadeIn(movies), LaggedStart(*[FadeIn(c) for c in grid], lag_ratio=0.02), run_time=2.2)
        self.play(Write(rlabel), FadeIn(note))
        self.wait(1.2)

        # 2. the two thin factors, placed so each cell sits where its user's row meets its movie's column
        pcells = VGroup(*[self.cell(p_pos(u, f), P[u, f], "factor") for u in range(n_u) for f in range(2)])
        qcells = VGroup(*[self.cell(q_pos(f, i), Q[i, f], "factor") for f in range(2) for i in range(n_m)])
        plabel = MathTex(r"P", r"\ \text{(users} \times k)", font_size=30).next_to(pcells, DOWN, buff=0.25)
        qlabel = MathTex(r"Q^{\mathsf T}", font_size=34).next_to(qcells, RIGHT, buff=0.3)
        qsub = MathTex(r"(k \times \text{movies})", font_size=26).next_to(qlabel, DOWN, buff=0.1, aligned_edge=LEFT)
        headline = MathTex(r"R \approx P\,Q^{\mathsf T}", font_size=60).move_to([-4.6, 3.1, 0])
        how = Tex(r"ALS fits $P$ and $Q$ to the\\rated cells only, $k=2$ tastes", font_size=28, color=GREY_B).next_to(headline, DOWN, buff=0.25)
        self.play(FadeOut(rlabel, shift=DOWN * 0.2), users.animate.shift(LEFT * 2 * pitch + LEFT * 0.35),
                  run_time=0.8)
        self.play(GrowFromEdge(pcells, RIGHT), GrowFromEdge(qcells, DOWN), Write(headline), run_time=1.4)
        self.play(Write(plabel), Write(qlabel), FadeIn(qsub), FadeIn(how))
        self.wait(1.5)

        # 3. one gap: Ana x Raiders = Ana's row of P . Raiders' column of Q^T
        u, i = 0, 3
        hi_p = SurroundingRectangle(VGroup(pcells[2 * u], pcells[2 * u + 1]), color=YELLOW, buff=0.04)
        hi_q = SurroundingRectangle(VGroup(qcells[i], qcells[n_m + i]), color=YELLOW, buff=0.04)
        hi_c = SurroundingRectangle(cells[u, i], color=YELLOW, buff=0.04)
        dot = MathTex(rf"{P[u, 0]:.1f} \cdot {Q[i, 0]:.1f} + {P[u, 1]:.1f} \cdot {Q[i, 1]:.1f} = {P[u] @ Q[i]:.1f}",
                      font_size=34, color=YELLOW).next_to(how, DOWN, buff=0.45)
        who = Tex(rf"{CF_USERS[u]} $\times$ {CF_MOVIES[i]}:", font_size=28, color=YELLOW).next_to(dot, UP, buff=0.12)
        self.play(Create(hi_p), Create(hi_q), Create(hi_c))
        self.play(FadeIn(who), Write(dot))
        filled = self.cell(pos(u, i), Rhat[u, i], "predicted")
        self.play(ReplacementTransform(cells[u, i], filled))
        cells[u, i] = filled
        self.wait(1.2)
        self.play(FadeOut(hi_p, hi_q, hi_c, who, dot))

        # 4. every other gap the same way
        gaps = [(a, b) for a in range(n_u) for b in range(n_m) if not CF_MASK[a, b] and (a, b) != (u, i)]
        news = {g: self.cell(pos(*g), Rhat[g], "predicted") for g in gaps}
        self.play(LaggedStart(*[ReplacementTransform(cells[g], news[g]) for g in gaps], lag_ratio=0.08), run_time=2.5)

        # 5. legend + footnote: the final frame is the infographic
        chips = VGroup(*[VGroup(Square(0.34).set_fill(self.star_color(r), 1).set_stroke(GREY_A, 1),
                                MathTex(str(r), font_size=24)).arrange(DOWN, buff=0.08) for r in range(1, 6)]).arrange(RIGHT, buff=0.12)
        stars = Tex("stars", font_size=24, color=GREY_B).next_to(chips, RIGHT, buff=0.15)
        rated = VGroup(Square(0.34).set_fill(self.star_color(4), 1).set_stroke(GREY_A, 2),
                       Tex("rated", font_size=26)).arrange(RIGHT, buff=0.15)
        pred_sq = Square(0.34).set_fill(self.star_color(4), 0.55).set_stroke(width=0)
        pred = VGroup(VGroup(pred_sq, DashedVMobject(Square(0.34).set_stroke(GREY_A, 2), num_dashes=12)),
                      Tex("predicted", font_size=26)).arrange(RIGHT, buff=0.15)
        scale = VGroup(chips, stars).scale(0.9).next_to(how, DOWN, buff=0.4)         # under the headline
        key = VGroup(rated, pred).arrange(DOWN, buff=0.2, aligned_edge=LEFT).to_corner(DL, buff=0.45)
        legend = VGroup(scale, key)
        foot = side(Tex(r"Toy ratings\\(made up).\\[4pt] Predictions are\\capped at 5 stars.",
                        font_size=26, color=GREY_B, tex_environment="flushleft"))
        self.play(FadeIn(legend), Transform(note, foot))
        self.wait(4)
