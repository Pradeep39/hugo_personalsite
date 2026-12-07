# %% [markdown]
# # 3. Higher Dimensional Systems of Linear Equations
# Rank, singularity and non-singularity as pictures. In 2D each equation is a line; in 3D each
# equation is a plane. A non-zero determinant means the lines/planes meet in exactly one point.

# %% scene LineCases
class LineCases(Scene):
    """One continuous story (post video: SOE_plots): the red line rotates towards parallel while det
    counts down to 0 and the meeting point runs off to infinity; then it slides onto the yellow line.
    The determinant's second row is the red line's live (a, b), and its equation rides on the line."""

    def construct(self):
        title_card(self, r"When do two lines meet?", r"watch the determinant as the second line turns")
        ax = Axes(x_range=[-2, 4, 1], y_range=[-3, 5, 1], x_length=6.5, y_length=6.5,
                  axis_config={"include_numbers": True, "font_size": 24}).to_edge(RIGHT, buff=0.6)
        self.add(ax)
        X0, X1, Y0, Y1 = -2, 4, -3, 5

        def clipped(a, b, c, col, dashed=False):
            xs = [x for x in np.linspace(X0, X1, 801) if Y0 <= (c - a * x) / b <= Y1]
            g = ax.plot(lambda x: (c - a * x) / b, x_range=[xs[0], xs[-1]], color=col, stroke_width=5)
            return DashedVMobject(g, num_dashes=40) if dashed else g

        base = clipped(2, 1, 3, YELLOW)
        base_lab = MathTex("2x + y = 3", color=YELLOW, font_size=34).next_to(ax.c2p(2.75, -2.5), RIGHT, buff=0.2)
        self.play(Create(base), FadeIn(base_lab))

        s = ValueTracker(0)
        C1, C2, C3 = np.array([1, 1, 2.0]), np.array([4, 2, 11.0]), np.array([4, 2, 6.0])

        def coef():
            v = s.get_value()
            return C1 + (C2 - C1) * v if v <= 1 else C2 + (C3 - C2) * (v - 1)

        def red_line():
            a, b, c = coef()
            return clipped(a, b, c, RED, dashed=s.get_value() > 1.999)

        def segment():
            a, b, c = coef()
            xs = [x for x in np.linspace(X0, X1, 801) if Y0 <= (c - a * x) / b <= Y1]
            return [np.array([x, (c - a * x) / b]) for x in (xs[0], xs[-1])]

        def fmt1(v):
            return f"{v:.1f}"

        def red_label():
            # on the line, like the yellow label, and pushed to the side away from the yellow line
            a, b, c = coef()
            top, bottom = segment()
            q = top + 0.3 * (bottom - top)
            away = np.sign(2 * q[0] + q[1] - 3) or 1.0
            d = away * np.array([2.0, 1.0, 0]) / np.sqrt(5)
            t = MathTex(rf"{fmt1(a)}x + {fmt1(b)}y = {fmt1(c)}", color=RED, font_size=34)
            t.next_to(ax.c2p(*q), d, buff=0.15)
            t.add_background_rectangle(opacity=0.75, buff=0.06)
            return t

        def meet():
            a, b, c = coef()
            d = 2 * b - a
            if abs(d) < 1e-6:
                return VGroup()
            x = (3 * b - c) / d
            y = 3 - 2 * x
            if not (X0 <= x <= X1 and Y0 <= y <= Y1):
                return VGroup()
            return VGroup(Dot(ax.c2p(x, y), color=WHITE, radius=0.08),
                          MathTex(rf"({x:.2f},\ {y:.2f})", font_size=28).next_to(ax.c2p(x, y), RIGHT, buff=0.15))

        line2, lab2, pt = always_redraw(red_line), always_redraw(red_label), always_redraw(meet)
        # the red line is ax + by = c: its a and b form the matrix's second row, live
        mtx = live_matrix(r"\det", lambda: [[2, 1], [coef()[0], coef()[1]]], font_size=34, h_buff=1.1, equals=False).to_corner(UL)
        val = live_readout("", lambda: 2 * coef()[1] - coef()[0], font_size=34)
        val.next_to(mtx, RIGHT, buff=0.1)
        det = VGroup(mtx, val)
        self.play(Create(line2), FadeIn(lab2), FadeIn(pt), FadeIn(det))
        self.play(Flash(ax.c2p(1, 1), color=WHITE, flash_radius=0.4))

        def verdict(tex, col=WHITE):
            v = text_caption(tex, 30, color=col)
            return v.next_to(det, DOWN, aligned_edge=LEFT, buff=0.3)

        v = verdict(r"non-singular: the lines meet once, at $(1,\,1)$")
        self.play(FadeIn(v))
        self.wait(1.5)
        v2 = verdict(r"turning towards parallel: $\det \to 0$,\\ the meeting point runs away")
        self.play(ReplacementTransform(v, v2))
        self.play(s.animate.set_value(1), run_time=5, rate_func=smooth)
        v3 = verdict(r"singular, $\det = 0$: parallel lines, no solution", col=RED)
        self.play(ReplacementTransform(v2, v3))
        self.wait(1.5)
        v4 = verdict(r"sliding over...")
        self.play(ReplacementTransform(v3, v4))
        self.play(s.animate.set_value(2), run_time=3, rate_func=smooth)
        v5 = verdict(r"singular, $\det = 0$: the same line,\\ infinitely many solutions", col=YELLOW)
        self.play(ReplacementTransform(v4, v5), Indicate(base, color=YELLOW, scale_factor=1.02))
        self.wait(2.5)


# %% [markdown]
# ## Planes in 3D
# Each equation a x + b y + c z = d is a plane. The four systems from the post:
# a unique solution (rank 3), a common line (rank 2), one repeated plane (rank 1), and parallel
# planes with no solution at all.

# %% helper
class PlanesScene(ThreeDScene):
    PLANES = []          # [(normal, d, colour, label)]
    CENTRE = (1, 1, 1)   # point the camera looks at
    NOTE = ""
    EXTRA = None         # "point", "line", "same" or None
    CAMERA = (68, -50)   # (phi, theta) in degrees at the start
    ROTATION = 0.08      # ambient orbit, radians per second
    HALF = 1.9           # half-size of each plane patch

    def plane(self, axes, n, d, col, half=None):
        half = half or self.HALF
        n = np.array(n, float)
        p0 = n * d / n.dot(n)
        # in-plane directions, centred on the point of the plane nearest CENTRE
        c = np.array(self.CENTRE, float)
        p0 = c - (n.dot(c) - d) / n.dot(n) * n
        e1 = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.9 * np.linalg.norm(n) else [0, 1, 0])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(n, e1)
        e2 /= np.linalg.norm(e2)
        return Surface(lambda u, v: axes.c2p(*(p0 + u * e1 + v * e2)), u_range=[-half, half], v_range=[-half, half],
                       resolution=(6, 6), fill_color=col, fill_opacity=0.42, stroke_color=col, stroke_width=0.5,
                       checkerboard_colors=False)

    TITLE = ""
    SUBTITLE = None

    def construct(self):
        title_card(self, self.TITLE, self.SUBTITLE)
        axes = ThreeDAxes(x_range=[-1, 4, 1], y_range=[-1, 4, 1], z_range=[-1, 4, 1], x_length=6, y_length=6, z_length=6)
        axes.shift(-axes.c2p(*self.CENTRE))
        labels = VGroup(axes.get_x_axis_label("x"), axes.get_y_axis_label("y"), axes.get_z_axis_label("z"))
        self.set_camera_orientation(phi=self.CAMERA[0] * DEGREES, theta=self.CAMERA[1] * DEGREES, zoom=0.95)
        self.add(axes, labels)
        legend = VGroup()
        for i, (n, d, col, lab) in enumerate(self.PLANES):
            m = MathTex(lab, color=col, font_size=34)
            legend.add(m)
        legend.arrange(DOWN, aligned_edge=LEFT, buff=0.2).to_corner(UL)
        legend.add_background_rectangle(opacity=0.85, buff=0.15)
        self.add_fixed_in_frame_mobjects(legend)
        self.remove(legend)
        self.play(FadeIn(legend[0]))
        self.begin_ambient_camera_rotation(rate=self.ROTATION)
        if self.EXTRA == "same":
            # all three equations are one plane: draw it once and light it up for each equation
            # (three identical surfaces would z-fight into a checkerboard)
            n, d, col, _ = self.PLANES[0]
            pl = self.plane(axes, n, d, col)
            self.play(FadeIn(pl), FadeIn(legend[1]), run_time=1.2)
            for i, (_, _, c2, _) in enumerate(self.PLANES[1:], start=2):
                self.play(pl.animate.set_fill(c2, opacity=0.55), FadeIn(legend[i]), run_time=1.0)
            self.play(pl.animate.set_fill(YELLOW, opacity=0.5), run_time=0.8)
        else:
            for i, (n, d, col, lab) in enumerate(self.PLANES):
                u = np.array(n, float) / np.linalg.norm(n)
                # each plane glides in along its normal
                self.play(FadeIn(self.plane(axes, n, d, col), shift=-1.2 * u), FadeIn(legend[i + 1]), run_time=1.4)
        if self.EXTRA == "point":
            p = Dot3D(axes.c2p(2, 2, 2), radius=0.12, color=WHITE)
            self.play(FadeIn(p, scale=3))
            self.play(Indicate(p, scale_factor=2.2, color=YELLOW), run_time=1.2)
        elif self.EXTRA == "line":
            l = Line3D(axes.c2p(-1.5, 2.5, 1), axes.c2p(2.5, -1.5, 1), color=WHITE, thickness=0.03)
            self.play(Create(l), run_time=1.5)
            self.play(l.animate.set_color(YELLOW), run_time=0.8)
        note = Tex(self.NOTE, font_size=32).to_corner(DL)
        note.add_background_rectangle(opacity=0.85, buff=0.12)
        self.add_fixed_in_frame_mobjects(note)
        self.play(FadeIn(note))
        self.wait(7)
        self.stop_ambient_camera_rotation()


# %% scene NonSingularPlanes
class NonSingularPlanes(PlanesScene):
    """x+y+z=6, x+y-z=2, 2x+y+z=8: three planes meeting in the single point (2,2,2)."""
    PLANES = [((1, 1, 1), 6, BLUE, "x + y + z = 6"), ((1, 1, -1), 2, RED, "x + y - z = 2"), ((2, 1, 1), 8, GREEN, "2x + y + z = 8")]
    CENTRE = (2, 2, 2)
    NOTE = r"non-singular, rank 3: one solution $(2,\,2,\,2)$"
    TITLE = r"Three planes, one point"
    SUBTITLE = r"a non-zero determinant: rank 3"
    EXTRA = "point"


# %% scene Rank2Planes
class Rank2Planes(PlanesScene):
    """x+y+z=2, x+y+2z=3, 2x+2y+3z=5 (= sum of the first two): the planes share the line (t, 1-t, 1)."""
    PLANES = [((1, 1, 1), 2, BLUE, "x + y + z = 2"), ((1, 1, 2), 3, RED, "x + y + 2z = 3"), ((2, 2, 3), 5, GREEN, "2x + 2y + 3z = 5")]
    CENTRE = (0.5, 0.5, 1)
    NOTE = r"singular, rank 2: the planes share a line, infinitely many solutions"
    TITLE = r"Rank 2: a shared line"
    SUBTITLE = r"the third equation is the sum of the first two"
    EXTRA = "line"
    CAMERA = (72, -80)   # the orbit passes the view along the shared line (1,-1,0): planes look like pages of a book


# %% scene Rank1Planes
class Rank1Planes(PlanesScene):
    """x+y+z=2, 2x+2y+2z=4, 3x+3y+3z=6: the same plane three times."""
    PLANES = [((1, 1, 1), 2, BLUE, "x + y + z = 2"), ((2, 2, 2), 4, RED, "2x + 2y + 2z = 4"), ((3, 3, 3), 6, GREEN, "3x + 3y + 3z = 6")]
    CENTRE = (0.67, 0.67, 0.67)
    NOTE = r"singular, rank 1: one plane, infinitely many solutions"
    TITLE = r"Rank 1: one plane, three times"
    SUBTITLE = r"every equation is a multiple of the first"
    EXTRA = "same"


# %% scene ParallelPlanes
class ParallelPlanes(PlanesScene):
    """x+y+z=2, 2x+2y+2z=3, 3x+3y+3z=5: three parallel planes that never meet."""
    PLANES = [((1, 1, 1), 2, BLUE, "x + y + z = 2"), ((2, 2, 2), 3, RED, "2x + 2y + 2z = 3"), ((3, 3, 3), 5, GREEN, "3x + 3y + 3z = 5")]
    CENTRE = (0.6, 0.6, 0.6)
    NOTE = r"inconsistent: parallel planes, no solution"
    TITLE = r"Parallel planes"
    SUBTITLE = r"same direction, different offsets: no solution"
    CAMERA = (80, -75)   # orbit through the side view (perpendicular to the normal (1,1,1))
    ROTATION = 0.05
