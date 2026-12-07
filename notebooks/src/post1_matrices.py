# %% [markdown]
# # 1. Gentle Introduction to Matrices and Linear Algebra
# Animations for the post. A matrix is a transformation of space: its columns are where the basis
# vectors î (green) and ĵ (red) land, and its determinant is the factor by which areas (2D) or
# volumes (3D) are scaled. Each 2D scene shows two live readouts while the plane moves: the area
# (always |det|, never negative) and the determinant itself, whose sign shows whether the plane
# has been mirrored. The matrix A in the corner is live: its values change from the identity to
# their final values, and the space follows it.
# Run the setup cell first, then any scene cell.

# %% still UnitSquare
class UnitSquare(LTScene):
    """The unit square [[0,1,1,0],[0,0,1,1]] with the basis vectors (post image: unit_square)."""

    def construct(self):
        self.add_unit_square()
        self.add(caption(r"\text{unit square}\ \begin{bmatrix}0 & 1 & 1 & 0\\ 0 & 0 & 1 & 1\end{bmatrix}").to_corner(UL))
        self.add(caption(r"\hat{\imath}=(1,0)", color=GREEN).move_to([1.6, -0.5, 0]))
        self.add(caption(r"\hat{\jmath}=(0,1)", color=RED).move_to([-1.3, 1.2, 0]))
        self.add(caption(r"\text{area} = 1", font_size=32).move_to([2.6, 1.4, 0]))


# %% [markdown]
# ## Transforming the unit square
# One base class drives all the 2D examples: a short title, the matrix, a live area readout and
# motion trails on the tips of î and ĵ while the plane moves, then labels and the determinant.
# `STEPS` lets a scene do it in stages, e.g. stretch first and then rotate along an arc.

# %% helper
class UnitSquareTransform(LTScene):
    MATRIX = [[1, 0], [0, 1]]
    TITLE = ""
    SUBTITLE = None
    NOTE = ""
    STEPS = None     # [(matrix, path_arc)]; default is a single straight-line move to MATRIX

    def construct(self):
        M = np.array(self.MATRIX, dtype=float)
        title_card(self, self.TITLE, self.SUBTITLE)
        self.add_unit_square()
        i_vec, j_vec = self.basis_vectors
        # live: A's columns are wherever the green and red basis vectors are right now, so its values
        # start at I and end at the final A, and its determinant is always the signed area below
        cur = lambda: np.column_stack([i_vec.get_end()[:2], j_vec.get_end()[:2]])
        mtx = live_matrix("A", cur, font_size=34).to_corner(UL)
        # area is a magnitude, |det|; the sign of the signed area is the determinant (orientation)
        area = live_readout(r"\text{area} = |\det|", lambda: abs(signed_area(self.square)), font_size=34)
        area.next_to(mtx, DOWN, aligned_edge=LEFT)
        det = live_readout(r"\det", lambda: signed_area(self.square), font_size=34, color=YELLOW)
        det.next_to(area, DOWN, aligned_edge=LEFT)
        self.play(FadeIn(mtx), FadeIn(area), FadeIn(det))
        trails = VGroup(trail(i_vec.get_end, GREEN), trail(j_vec.get_end, RED))
        self.add(trails)
        self.wait(0.4)
        for step, arc in self.STEPS or [(M, 0)]:
            self.apply_matrix(step, path_arc=arc, run_time=3, rate_func=smooth)
            self.wait(0.3)
        i_end, j_end = M[:, 0], M[:, 1]
        self.play(Flash(np.array([*i_end, 0]), color=GREEN, flash_radius=0.35),
                  Flash(np.array([*j_end, 0]), color=RED, flash_radius=0.35), run_time=0.8)

        def away(tip, other):  # put each label beyond its tip, pushed away from the other arrow
            u = tip / (np.linalg.norm(tip) or 1)
            w = tip - other
            w = w / (np.linalg.norm(w) or 1)
            d = u + 0.8 * w
            return np.array([*(d / (np.linalg.norm(d) or 1)), 0])

        li = caption(rf"A\hat{{\imath}} = ({fmt(i_end[0])},\ {fmt(i_end[1])})", font_size=30, color=GREEN)
        lj = caption(rf"A\hat{{\jmath}} = ({fmt(j_end[0])},\ {fmt(j_end[1])})", font_size=30, color=RED)
        li.next_to(np.array([*i_end, 0]), away(i_end, j_end), buff=0.2)
        lj.next_to(np.array([*j_end, 0]), away(j_end, i_end), buff=0.2)
        self.play(FadeIn(li, scale=0.8), FadeIn(lj, scale=0.8))
        self.play(Circumscribe(det, color=YELLOW))
        note = text_caption(self.NOTE, font_size=30).to_corner(UR)
        self.play(FadeIn(note, shift=LEFT * 0.3))
        self.wait(2)


# %% scene UnitSquare4x
class UnitSquare4x(UnitSquareTransform):
    """[[2,0],[0,2]]: both basis vectors doubled, area x4 (post: unit_square_4x)."""
    MATRIX = [[2, 0], [0, 2]]
    TITLE = r"Scaling space"
    SUBTITLE = r"every length doubles, so every area quadruples"
    NOTE = r"area $\times 4$: both axes stretched by 2"


# %% scene UnitSquare3x
class UnitSquare3x(UnitSquareTransform):
    """[[2,1],[1,2]]: the square becomes a rhombus of area 3 (post: unit_square_3x)."""
    MATRIX = [[2, 1], [1, 2]]
    TITLE = r"Stretch and shear"
    SUBTITLE = r"$\hat\imath \to (2,1)$, $\hat\jmath \to (1,2)$"
    NOTE = r"area $\times 3$: square $\rightarrow$ rhombus"


# %% scene UnitSquare3xRotate180
class UnitSquare3xRotate180(UnitSquareTransform):
    """[[-2,-1],[-1,-2]] = -[[2,1],[1,2]]: area 3, then a 180-degree turn (post: unit_square_3x_180r).
    Animated as stretch, then a true rotation along an arc, so the area stays 3 while it turns."""
    MATRIX = [[-2, -1], [-1, -2]]
    STEPS = [([[2, 1], [1, 2]], 0), ([[-1, 0], [0, -1]], PI)]
    TITLE = r"Stretch, then turn $180^\circ$"
    SUBTITLE = r"$-A$ is $A$ followed by a half turn"
    NOTE = r"area $\times 3$, turned $180^\circ$ ($\det$ stays $+3$)"


# %% scene UnitSquare3xFlipA
class UnitSquare3xFlipA(UnitSquareTransform):
    """[[2,1],[-1,-2]]: det = -3. Area x3 and the plane is mirrored; watch the area pass through 0 and turn
    negative. The post called this a 90-degree rotation; a negative determinant means a flip (post: unit_square_3x_90cr)."""
    MATRIX = [[2, 1], [-1, -2]]
    TITLE = r"A negative determinant"
    SUBTITLE = r"$\det$ passes through $0$ and turns negative: space is mirrored"
    NOTE = r"area $\times 3$, mirrored: $\det < 0$ flips orientation"


# %% scene UnitSquare3xFlipB
class UnitSquare3xFlipB(UnitSquareTransform):
    """[[-2,-1],[1,2]]: det = -3, the mirror image of FlipA (post: unit_square_3x_90acr)."""
    MATRIX = [[-2, -1], [1, 2]]
    TITLE = r"Mirrored the other way"
    SUBTITLE = r"$\hat\imath$ and $\hat\jmath$ swap sides"
    NOTE = r"area $\times 3$, mirrored: $\det = -3$"


# %% scene UnitSquare3xRotate90
class UnitSquare3xRotate90(UnitSquareTransform):
    """Optional: a genuine 90-degree clockwise turn of the rhombus, R·[[2,1],[1,2]] = [[1,2],[-2,-1]], det = +3."""
    MATRIX = [[1, 2], [-2, -1]]
    STEPS = [([[2, 1], [1, 2]], 0), ([[0, 1], [-1, 0]], -PI / 2)]
    TITLE = r"Stretch, then turn $90^\circ$"
    SUBTITLE = r"a true rotation keeps $\det = +3$"
    NOTE = r"area $\times 3$, turned $90^\circ$ clockwise ($\det = +3$)"


# %% [markdown]
# ## Why the determinant is ad − bc
# The parallelogram spanned by (a, c) and (b, d) sits inside an (a+b) × (c+d) box. Slide out two
# triangles of area ac/2, two of area bd/2 and two rectangles of area bc: what remains is the
# parallelogram, so its area is (a+b)(c+d) − ac − bd − 2bc = ad − bc. Shown with a=2, b=1, c=1, d=2.

# %% scene DeterminantFormula
class DeterminantFormula(Scene):
    """Area argument for det = ad - bc: the box around the parallelogram minus its corners (post: determinant_formula)."""
    SLOW = 1.35  # every animation runs this much slower than Manim's default pace

    def play(self, *anims, **kw):
        kw["run_time"] = kw.get("run_time", 1.0) * self.SLOW
        super().play(*anims, **kw)

    def wait(self, duration=1.0, *args, **kw):
        super().wait(duration * self.SLOW, *args, **kw)

    def construct(self):
        a, b, c, d = 2, 1, 1, 2
        A_COL, B_COL = GREEN, RED                      # first column (a, c), second column (b, d)
        AC, BD, BC = MAROON_C, TEAL_D, PURPLE_C        # the three kinds of corner pieces
        title_card(self, r"Where does $ad - bc$ come from?", r"the box around the parallelogram, minus its corners")
        k = 1.45
        O = LEFT * 5.6 + DOWN * 2.35
        P = lambda x, y: O + RIGHT * x * k + UP * y * k
        grid = NumberPlane(x_range=[-1, 4], y_range=[-1, 4], x_length=5 * k, y_length=5 * k,
                           background_line_style={"stroke_opacity": 0.18, "stroke_width": 1},
                           axis_config={"stroke_opacity": 0.45})
        grid.shift(O - grid.c2p(0, 0))
        self.add(grid)

        # 1. the two column vectors and the parallelogram they span
        u = Arrow(P(0, 0), P(a, c), buff=0, color=A_COL, stroke_width=6, max_tip_length_to_length_ratio=0.12).set_z_index(6)
        v = Arrow(P(0, 0), P(b, d), buff=0, color=B_COL, stroke_width=6, max_tip_length_to_length_ratio=0.12).set_z_index(6)
        para = Polygon(P(0, 0), P(a, c), P(a + b, c + d), P(b, d), color=YELLOW, fill_opacity=0.45, stroke_width=3).set_z_index(5)
        detm = MathTex(r"\det", r"\begin{bmatrix} a & b \\ c & d \end{bmatrix}", font_size=46)
        L = 0.6  # left edge of the formula column
        detm.move_to(RIGHT * L + UP * 3.0, aligned_edge=LEFT)
        ents = detm[1]
        # colour the entries by column: a, c green; b, d red  (glyph order: [ a b c d ])
        for i, col in zip(range(1, 5), [A_COL, B_COL, A_COL, B_COL]):
            ents[i].set_color(col)
        self.play(FadeIn(detm), GrowArrow(u), GrowArrow(v))
        self.play(DrawBorderThenFill(para))

        # 2. the box, with every side measured (each side is one green and one red length)
        box = Rectangle(width=(a + b) * k, height=(c + d) * k, color=WHITE, stroke_width=3).move_to(P((a + b) / 2, (c + d) / 2)).set_z_index(7)

        def brace(p, q, direction, tex, col):
            br = BraceBetweenPoints(p, q, direction, buff=0.08)
            lab = MathTex(tex, color=col, font_size=40).next_to(br, direction, buff=0.1)
            return VGroup(br, lab)

        bot_a, bot_b = brace(P(0, 0), P(a, 0), DOWN, "a", A_COL), brace(P(a, 0), P(a + b, 0), DOWN, "b", B_COL)
        top_b, top_a = brace(P(0, c + d), P(b, c + d), UP, "b", B_COL), brace(P(b, c + d), P(a + b, c + d), UP, "a", A_COL)
        lft_d, lft_c = brace(P(0, 0), P(0, d), LEFT, "d", B_COL), brace(P(0, d), P(0, c + d), LEFT, "c", A_COL)
        rgt_c, rgt_d = brace(P(a + b, 0), P(a + b, c), RIGHT, "c", A_COL), brace(P(a + b, c), P(a + b, c + d), RIGHT, "d", B_COL)
        braces = VGroup(bot_a, bot_b, top_b, top_a, lft_d, lft_c, rgt_c, rgt_d)

        eq1 = MathTex(r"\text{box}", r"=", r"(a+b)(c+d)", font_size=42)
        eq1.next_to(detm, DOWN, buff=0.5).align_to(detm, LEFT)
        self.play(Create(box), LaggedStart(*[FadeIn(g, shift=g[1].get_center() - g[0].get_center()) for g in braces], lag_ratio=0.08),
                  run_time=1.6)
        self.play(Write(eq1))
        eq2 = MathTex(r"=", r"ac + ad + bc + bd", font_size=42)
        eq2.next_to(eq1, DOWN, buff=0.3).align_to(eq1[1], LEFT)
        self.play(Write(eq2))
        self.wait(0.6)

        # 3. the six corner pieces, each with its base and height shown by the braces
        def piece(pts, col, tex, fs=34):
            poly = Polygon(*pts, stroke_color=col, stroke_width=2, fill_color=col, fill_opacity=0.75).set_z_index(3)
            lab = MathTex(tex, font_size=fs).move_to(poly.get_center_of_mass()).set_z_index(8)
            return VGroup(poly, lab)

        ac_lo = piece([P(0, 0), P(a, 0), P(a, c)], AC, "ac/2", 34)
        ac_hi = piece([P(b, d), P(b, c + d), P(a + b, c + d)], AC, "ac/2", 34)
        bd_lf = piece([P(0, 0), P(0, d), P(b, d)], BD, r"\frac{bd}{2}", 34)
        bd_rt = piece([P(a, c), P(a + b, c), P(a + b, c + d)], BD, r"\frac{bd}{2}", 34)
        bc_dr = piece([P(a, 0), P(a + b, 0), P(a + b, c), P(a, c)], BC, "bc", 38)
        bc_ul = piece([P(0, d), P(b, d), P(b, c + d), P(0, c + d)], BC, "bc", 38)
        # nudge the triangle labels towards their right angle so they sit well inside
        ac_lo[1].shift(DOWN * 0.08 + RIGHT * 0.15); ac_hi[1].shift(UP * 0.08 + LEFT * 0.15)
        bd_lf[1].shift(LEFT * 0.06 + UP * 0.12); bd_rt[1].shift(RIGHT * 0.06 + DOWN * 0.12)

        minus = [MathTex(r"-\,ac", font_size=42, color=AC),
                 MathTex(r"-\,bd", font_size=42, color=BD),
                 MathTex(r"-\,2bc", font_size=42, color=BC)]
        row = VGroup(*minus).arrange(RIGHT, buff=0.35)
        row.next_to(eq2, DOWN, buff=0.35).align_to(eq2[0], LEFT)
        steps = [
            ((ac_lo, ac_hi), (bot_a, rgt_c, top_a, lft_c), (r"2 \text{ triangles, base } a \text{, height } c", r"2\cdot\tfrac{ac}{2} = ac")),
            ((bd_lf, bd_rt), (lft_d, top_b, rgt_d, bot_b), (r"2 \text{ triangles, base } b \text{, height } d", r"2\cdot\tfrac{bd}{2} = bd")),
            ((bc_dr, bc_ul), (bot_b, rgt_c, top_b, lft_c), (r"2 \text{ rectangles, } b \times c", r"2bc")),
        ]
        note = None
        for ((p1, p2), brs, why), term in zip(steps, minus):
            col = p1[0].get_fill_color()
            new_note = VGroup(*[MathTex(t, font_size=34, color=col) for t in why]).arrange(DOWN, aligned_edge=LEFT, buff=0.2)
            new_note.move_to(RIGHT * L + DOWN * 2.9, aligned_edge=LEFT)
            self.play(FadeIn(p1), FadeIn(p2), *[g.animate.set_color(col) for g in brs],
                      FadeIn(new_note) if note is None else ReplacementTransform(note, new_note), run_time=0.9)
            note = new_note
            self.play(*[Indicate(g[1], color=col, scale_factor=1.3) for g in brs], run_time=1.0)
            self.play(TransformFromCopy(VGroup(p1[1], p2[1]), term), run_time=1.0)
            self.wait(0.6)
            self.play(*[g[0].animate.set_color(WHITE) for g in brs],
                      *[g[1].animate.set_color(A_COL if g[1].get_tex_string() in ("a", "c") else B_COL) for g in brs],
                      *[p[0].animate.set_fill(opacity=0.28).set_stroke(opacity=0.4) for p in (p1, p2)],
                      *[p[1].animate.set_opacity(0.6) for p in (p1, p2)], run_time=0.7)

        # 4. what is left is the parallelogram
        res = MathTex(r"= ad - bc", font_size=54, color=YELLOW)
        res.next_to(row, DOWN, buff=0.45).align_to(eq2[0], LEFT)
        num = MathTex(r"= 2\cdot 2 - 1\cdot 1 = 3", font_size=42)
        num.next_to(res, DOWN, buff=0.3).align_to(res, LEFT)
        self.play(FadeOut(note), Write(res))
        inside = MathTex("ad - bc", font_size=40, color=BLACK).move_to(para.get_center_of_mass()).set_z_index(9)
        self.play(Indicate(para, color=YELLOW, scale_factor=1.04), para.animate.set_fill(opacity=0.8),
                  TransformFromCopy(res[0][1:], inside), Write(num))
        # a box that stays around the result (a box around det + result would cut through the lines between them)
        frame = SurroundingRectangle(VGroup(res, num), color=YELLOW, buff=0.2, corner_radius=0.1, stroke_width=3)
        self.play(Create(frame), run_time=1.0)
        self.wait(2.5)


# %% [markdown]
# ## Transforming the unit cube
# In 3D the determinant scales volume. The values of A change smoothly from the identity to their
# final values, the cube follows, and a live readout shows its volume, |det A|, at every moment
# while the camera slowly orbits.

# %% helper
class UnitCubeTransform(ThreeDScene):
    MATRIX = np.eye(3)
    TITLE = ""
    SUBTITLE = None
    NOTE = ""
    RANGE = 3

    def construct(self):
        M = np.array(self.MATRIX, dtype=float)
        r = self.RANGE
        title_card(self, self.TITLE, self.SUBTITLE)
        axes = ThreeDAxes(x_range=[-1, r, 1], y_range=[-1, r, 1], z_range=[-1, r, 1],
                          x_length=(r + 1) * 1.1, y_length=(r + 1) * 1.1, z_length=(r + 1) * 1.1)
        # centre the middle of the motion in the frame (moving the camera would shift the labels)
        axes.shift(-axes.c2p(*(0.5 * (np.eye(3) + M) @ np.array([0.5, 0.5, 0.5]))))
        self.set_camera_orientation(phi=70 * DEGREES, theta=-45 * DEGREES, zoom=1.15)
        labels = VGroup(axes.get_x_axis_label("x"), axes.get_y_axis_label("y"), axes.get_z_axis_label("z"))
        self.add(axes, labels)
        t = ValueTracker(0)
        T = lambda: (1 - t.get_value()) * np.eye(3) + t.get_value() * M
        corners = [np.array(p, dtype=float) for p in [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]]
        faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 3, 7, 4)]
        O = axes.c2p(0, 0, 0)

        def solid():
            pts = [axes.c2p(*(T() @ p)) for p in corners]
            return VGroup(*[Polygon(*[pts[i] for i in f], stroke_color=WHITE, stroke_width=1.5,
                                    fill_color=BLUE, fill_opacity=0.45) for f in faces])

        def basis():
            # thick lines + tip dots: Arrow3D meshes rebuilt every frame would make this scene very slow
            out = VGroup()
            for e, col in zip(np.eye(3), [GREEN, RED, BLUE_B]):
                end = axes.c2p(*(T() @ e))
                out.add(Line(O, end, color=col, stroke_width=7), Dot(end, color=col, radius=0.07))
            return out

        cube, vecs = always_redraw(solid), always_redraw(basis)
        # one matrix A whose values change from I to their final values; the space follows it, so its
        # determinant is always the volume shown underneath
        mtx = live_matrix("A", T, font_size=34, scene=self, h_buff=1.05)
        mtx.to_corner(UL)
        vol = live_readout(r"\text{volume} = |\det A|", lambda: abs(float(np.linalg.det(T()))), font_size=36, scene=self)
        vol.next_to(mtx, DOWN, aligned_edge=LEFT, buff=0.25)
        self.add_fixed_in_frame_mobjects(mtx, vol)
        self.remove(mtx, vol)
        self.play(FadeIn(cube), FadeIn(vecs), FadeIn(mtx), FadeIn(vol))
        self.begin_ambient_camera_rotation(rate=0.12)
        self.wait(0.8)
        self.play(t.animate.set_value(1), run_time=4, rate_func=smooth)
        d = np.linalg.det(M)
        det = MathTex(rf"\det A = {fmt(round(d, 6))}", font_size=36, color=YELLOW)
        det.add_background_rectangle(opacity=0.85, buff=0.12)
        det.next_to(vol, DOWN, aligned_edge=LEFT)
        note = Tex(self.NOTE, font_size=32)
        note.add_background_rectangle(opacity=0.85, buff=0.12)
        note.to_corner(UR)
        self.add_fixed_in_frame_mobjects(det, note)
        self.remove(det, note)
        self.play(FadeIn(det, shift=DOWN * 0.2), FadeIn(note, shift=LEFT * 0.3))
        self.wait(4)
        self.stop_ambient_camera_rotation()


# %% scene UnitCubeToLine
class UnitCubeToLine(UnitCubeTransform):
    """All-ones matrix, det = 0: every column is (1,1,1), so the whole cube collapses onto one line (post: unit_cube_to_line)."""
    MATRIX = [[1, 1, 1], [1, 1, 1], [1, 1, 1]]
    TITLE = r"Determinant zero"
    SUBTITLE = r"all three columns point the same way"
    NOTE = r"$\det = 0$: the cube collapses onto a line"
    RANGE = 3


# %% scene UnitCube8x
class UnitCube8x(UnitCubeTransform):
    """2I, det = 8: every edge doubles, volume x8 (post: unit_cube_8x)."""
    MATRIX = [[2, 0, 0], [0, 2, 0], [0, 0, 2]]
    TITLE = r"Scaling in 3D"
    SUBTITLE = r"double every edge: $2 \times 2 \times 2$"
    NOTE = r"volume $\times 8$: every edge doubled"
    RANGE = 3


# %% scene UnitCube4x
class UnitCube4x(UnitCubeTransform):
    """[[2,1,1],[1,2,1],[1,1,2]], det = 4: volume x4, no longer a cube (post: unit_cube_4x)."""
    MATRIX = [[2, 1, 1], [1, 2, 1], [1, 1, 2]]
    TITLE = r"A slanted box"
    SUBTITLE = r"the cube becomes a parallelepiped"
    NOTE = r"volume $\times 4$: a slanted parallelepiped"
    RANGE = 4
