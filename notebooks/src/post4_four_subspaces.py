# %% [markdown]
# # 4. Four Fundamental Subspaces
# The column picture of A x = b, Gauss-Jordan elimination for the same system, and an animated
# view of the four fundamental subspaces.
#
# System:  2x + y = 3,  x + y = 2   →   x = 1, y = 1

# %% scene ColumnPicture
class ColumnPicture(Scene):
    """The column picture: 1·(2,1) + 1·(1,1) = (3,2), tip to tail, then the other order (post video: SOE_Vectors)."""

    def construct(self):
        title_card(self, r"The column picture", r"how much of each column adds up to $\vec b$?")
        plane = NumberPlane(x_range=[-1, 4.5, 1], y_range=[-1, 3, 1], x_length=5.5 * 1.5, y_length=4 * 1.5,
                            background_line_style={"stroke_color": BLUE_D, "stroke_opacity": 0.6},
                            axis_config={"include_numbers": True, "font_size": 24}).to_edge(RIGHT, buff=0.4).shift(DOWN * 0.3)
        P = lambda x, y: plane.c2p(x, y)
        self.add(plane)

        # left column: the system, then the same system as a combination of A's columns
        sysm = MathTex(r"\begin{cases} 2x + y = 3 \\ x + y = 2 \end{cases}", font_size=38)
        col = MathTex(r"x", r"\begin{bmatrix}2\\1\end{bmatrix}", r"+", r"y", r"\begin{bmatrix}1\\1\end{bmatrix}",
                      r"=", r"\begin{bmatrix}3\\2\end{bmatrix}", font_size=38)
        col[1].set_color(GREEN); col[4].set_color(RED); col[6].set_color(YELLOW)
        VGroup(sysm, col).arrange(DOWN, aligned_edge=LEFT, buff=0.5).to_corner(UL, buff=0.6)
        self.play(FadeIn(sysm))
        self.play(TransformFromCopy(sysm, col), run_time=1.2)
        self.wait(0.6)

        # the two columns and the target, all from the origin
        g = Arrow(P(0, 0), P(2, 1), buff=0, color=GREEN, stroke_width=7, max_tip_length_to_length_ratio=0.12).set_z_index(5)
        r = Arrow(P(0, 0), P(1, 1), buff=0, color=RED, stroke_width=7, max_tip_length_to_length_ratio=0.18).set_z_index(5)
        bt = DashedVMobject(Arrow(P(0, 0), P(3, 2), buff=0, color=YELLOW, stroke_width=5,
                                  max_tip_length_to_length_ratio=0.08), num_dashes=24).set_z_index(4)
        lg = MathTex(r"\begin{bmatrix}2\\1\end{bmatrix}", color=GREEN, font_size=30).next_to(P(2, 1), DOWN + RIGHT, buff=0.08)
        lr = MathTex(r"\begin{bmatrix}1\\1\end{bmatrix}", color=RED, font_size=30).next_to(P(1, 1), UP + LEFT, buff=0.08)
        lb = MathTex(r"\vec b = (3,2)", color=YELLOW, font_size=32).next_to(P(3, 2), UR, buff=0.1)
        self.play(TransformFromCopy(col[1], lg), GrowArrow(g), run_time=1.2)
        self.play(TransformFromCopy(col[4], lr), GrowArrow(r), run_time=1.2)
        self.play(TransformFromCopy(col[6], lb), Create(bt), run_time=1.2)
        self.wait(0.8)

        # no scaling needed: x = 1, y = 1
        one_x = MathTex("1", font_size=38).move_to(col[0])
        one_y = MathTex("1", font_size=38).move_to(col[3])
        note = Tex(r"no scaling needed: $x = 1,\ y = 1$", font_size=32, color=GREY_B).next_to(col, DOWN, aligned_edge=LEFT, buff=0.4)
        self.play(Transform(col[0], one_x), Transform(col[3], one_y), FadeIn(note, shift=UP * 0.2))
        self.wait(1.0)

        # tip to tail: the red column moves to the tip of the green one and lands on b
        step = VGroup(Tex(r"tip to tail: start the ", r"red", r" column", font_size=30),
                      Tex(r"at the tip of the ", r"green", r" one", font_size=30)).arrange(DOWN, aligned_edge=LEFT, buff=0.12)
        step[0][1].set_color(RED); step[1][1].set_color(GREEN)
        step.next_to(note, DOWN, aligned_edge=LEFT, buff=0.35)
        r2 = r.copy()
        self.play(FadeIn(step))
        self.play(r2.animate.shift(P(2, 1) - P(0, 0)), run_time=2.0)
        self.play(Flash(P(3, 2), color=YELLOW, flash_radius=0.4, num_lines=14), bt.animate.set_opacity(1), run_time=0.9)
        self.wait(1.0)

        # the other order gives the same b: the two paths form a parallelogram
        step2 = Tex(r"either order reaches $\vec b$", font_size=30).next_to(note, DOWN, aligned_edge=LEFT, buff=0.35)
        g2 = g.copy()
        self.play(ReplacementTransform(step, step2))
        self.play(g2.animate.shift(P(1, 1) - P(0, 0)), run_time=2.0)
        para = Polygon(P(0, 0), P(2, 1), P(3, 2), P(1, 1), stroke_width=0, fill_color=YELLOW, fill_opacity=0.18).set_z_index(1)
        self.play(FadeIn(para))
        sol = MathTex(r"1\begin{bmatrix}2\\1\end{bmatrix} + 1\begin{bmatrix}1\\1\end{bmatrix} = \begin{bmatrix}3\\2\end{bmatrix}",
                      font_size=38, color=YELLOW).next_to(step2, DOWN, aligned_edge=LEFT, buff=0.45)
        self.play(Write(sol))
        self.play(Create(SurroundingRectangle(sol, color=YELLOW, buff=0.15, corner_radius=0.1)))
        self.wait(2.5)


# %% scene EliminationThreeSteps
class EliminationThreeSteps(EliminationScene):
    """[[2,1|3],[1,1|2]] to Reduced Row Echelon Form in three row operations. The dot is b = A x for the
    solution x = (1,1); as the grid straightens to the identity it lands on the solution (post video: SOE_Adv_1)."""
    A = np.array([[2.0, 1.0], [1.0, 1.0]])
    X = np.array([1.0, 1.0])
    TITLE = r"Three steps to the solution"
    SUBTITLE = r"$2x + y = 3,\ \ x + y = 2$"
    STEPS = [
        (np.array([[1, 0], [-0.5, 1]]), r"Step 1: subtract $\tfrac{1}{2}R_1$ from $R_2$", (r"Row Echelon Form", ORANGE),
         r"R_2 - \tfrac{1}{2}R_1", 1),
        (np.array([[1, 0], [0, 2]]), r"Step 2: scale the pivot", r"pivot is now 1", r"2R_2", 1),
        (np.array([[0.5, -0.5], [0, 1]]), r"Step 3: subtract $R_2$ from $R_1$, halve", (r"Reduced Row Echelon Form", ORANGE),
         r"\tfrac{1}{2}(R_1 - R_2)", 0),
    ]
    DONE = r"the identity plane: $\vec b$ is the solution $x = 1,\ y = 1$"


# %% [markdown]
# ## The four fundamental subspaces
# An animated version of the classic picture: A maps Rⁿ to Rᵐ. Any x splits into a row-space part
# x_r and a null-space part x_n; A sends x_n to 0 and x_r to b, so A x = A x_r. Row space ⟂ null
# space (dimensions r and n − r); column space ⟂ left null space (dimensions r and m − r).

# %% scene FourSubspaces
class FourSubspaces(Scene):
    """Optional replacement for the Four_Subspaces.png infographic."""

    def construct(self):
        def space(col, label, dim, angle, centre, outward, w=2.9, h=1.8):
            r = Rectangle(width=w, height=h, fill_color=col, fill_opacity=0.55, stroke_width=0).rotate(angle).move_to(centre)
            # label toward the outer corner, away from the points and arrows in the middle
            t = Tex(label, font_size=30).move_to(r.get_center() + 0.55 * np.array(outward))
            d = MathTex(dim, font_size=28).next_to(r, LEFT if centre[0] < 0 else RIGHT, buff=0.1)
            return VGroup(r, t, d)

        title_card(self, r"The four fundamental subspaces", r"where $A$ sends every part of $\mathbb{R}^n$")
        title = MathTex(r"\mathbb{R}^n \xrightarrow{\ \ A\ \ } \mathbb{R}^m", font_size=48).to_edge(UP, buff=0.3)
        row = space(BLUE_D, "row space", r"\dim = r", 50 * DEGREES, [-3.3, 1.0, 0], [-0.7, 0.6, 0])
        null = space(YELLOW_D, "null space", r"\dim = n - r", -40 * DEGREES, [-3.3, -1.7, 0], [-0.9, -0.75, 0])
        colsp = space(RED_D, "column space", r"\dim = r", -50 * DEGREES, [3.3, 1.0, 0], [0.7, 0.6, 0])
        lnull = space(GREEN_D, "left null space", r"\dim = m - r", 40 * DEGREES, [3.3, -1.7, 0], [0.6, -0.7, 0])
        self.play(Write(title))
        self.play(FadeIn(row, shift=RIGHT * 0.3), FadeIn(null, shift=RIGHT * 0.3))
        self.play(FadeIn(colsp, shift=LEFT * 0.3), FadeIn(lnull, shift=LEFT * 0.3))
        xr = np.array([-3.0, 0.75, 0])
        xn = np.array([-3.0, -1.65, 0])
        x = np.array([-2.3, -0.55, 0])
        bpt = np.array([3.0, 0.75, 0])
        zero = np.array([2.7, -0.4, 0])
        dots = VGroup(*[Dot(p, color=WHITE) for p in (xr, xn, x, bpt)], Dot(zero, color=WHITE))
        labs = VGroup(MathTex(r"\vec x_r", font_size=34).next_to(xr, UP, buff=0.1),
                      MathTex(r"\vec x_n", font_size=34).next_to(xn, LEFT, buff=0.12),
                      MathTex(r"\vec x = \vec x_r + \vec x_n", font_size=32).next_to(x, DOWN + RIGHT, buff=0.1),
                      MathTex(r"\vec b", font_size=36).next_to(bpt, UP, buff=0.1),
                      MathTex(r"\vec 0", font_size=34).next_to(zero, DOWN, buff=0.1))
        self.play(FadeIn(dots[:3]), FadeIn(labs[:3]), Create(DashedLine(xr, x)), Create(DashedLine(xn, x)))
        a_r = Arrow(xr, bpt, buff=0.1, color=WHITE, stroke_width=4)
        a_x = Arrow(x, bpt, buff=0.1, color=YELLOW, stroke_width=4)
        a_n = Arrow(xn, zero, buff=0.1, color=WHITE, stroke_width=4)
        self.play(GrowArrow(a_r), FadeIn(dots[3]), FadeIn(labs[3]), FadeIn(MathTex(r"A\vec x_r = \vec b", font_size=30).move_to((xr + bpt) / 2 + UP * 0.35)))
        self.play(GrowArrow(a_n), FadeIn(dots[4]), FadeIn(labs[4]), FadeIn(MathTex(r"A\vec x_n = \vec 0", font_size=30).move_to((xn + zero) / 2 + DOWN * 0.35)))
        ax_lab = MathTex(r"A\vec x = \vec b", font_size=30, color=YELLOW).move_to((x + bpt) / 2 + UP * 0.3)
        self.play(GrowArrow(a_x), FadeIn(ax_lab))
        # every x in x_r + (null space) lands on the same b: slide x along the null-space direction
        nd = (xn - np.array([-3.3, -0.45, 0]))
        nd = nd / np.linalg.norm(nd)
        t = ValueTracker(0)
        moving = always_redraw(lambda: Arrow(x + t.get_value() * nd, bpt, buff=0.1, color=YELLOW, stroke_width=4))
        mdot = always_redraw(lambda: Dot(x + t.get_value() * nd, color=YELLOW))
        self.remove(a_x)
        self.add(moving, mdot)
        slide = text_caption(r"slide $\vec x$ along the null space: $A\vec x$ stays $\vec b$", 30, color=YELLOW).to_edge(UP, buff=1.0)
        self.play(FadeIn(slide))
        self.play(t.animate.set_value(0.9), run_time=1.6)
        self.play(t.animate.set_value(-0.6), run_time=2.0)
        self.play(t.animate.set_value(0), run_time=1.2)
        self.play(FadeOut(slide))
        box = MathTex(r"A\vec x = A(\vec x_r + \vec x_n) = A\vec x_r + A\vec x_n = A\vec x_r", font_size=38)
        box.to_edge(DOWN, buff=0.3)
        frame = SurroundingRectangle(box, color=RED, buff=0.15)
        self.play(Write(box), Create(frame))
        self.wait(3)
