# Shared setup for the blog animation notebooks (pradeepr.cloud, "Math Foundations for AI").
# Style follows the original manim.ipynb: Manim's dark background, LinearTransformationScene with
# coordinates, green î / red ĵ basis vectors, yellow unit square, 1920x1080 @ 60 fps.
from manim import *
import numpy as np

config.media_embed = True

# Same flag style as the original notebook. Movies are 1080p60 like the published videos.
param = "-v WARNING --progress_bar None -qh --disable_caching"
paramStill = "-v WARNING --progress_bar None -qh -s --disable_caching"
paramQuick = "-v WARNING --progress_bar None -ql --disable_caching"   # fast draft render


class LTScene(LinearTransformationScene):
    """LinearTransformationScene with coordinates on, plus a fix for a Manim CE bug.

    The Cairo renderer stores the mobjects of the last animation in scene.moving_mobjects, the
    same attribute LinearTransformationScene uses for its own list. Anything animated before
    apply_matrix (a caption, a dashed line) would be dragged along with a stale target and the
    render fails (and hangs). We never use add_moving_mobject, so clearing it is safe.
    """

    def __init__(self, show_coordinates=True, leave_ghost_vectors=False, **kwargs):
        LinearTransformationScene.__init__(
            self, show_coordinates=show_coordinates, leave_ghost_vectors=leave_ghost_vectors, **kwargs
        )

    def apply_function(self, function, added_anims=[], path_arc=0, **kwargs):
        """Same as Manim's, plus `path_arc`: move every point along an arc instead of a straight line,
        so a rotation really rotates (a straight-line morph of a rotation squashes space on the way)."""
        self.moving_mobjects = []
        kwargs.setdefault("run_time", 3)
        vectors = self.get_vector_movement(function)
        if path_arc:
            vectors.path_arc = path_arc
            vectors.path_func = path_along_arc(path_arc)
        anims = (
            [ApplyPointwiseFunction(function, t_mob, path_arc=path_arc) for t_mob in self.transformable_mobjects]
            + [vectors, self.get_transformable_label_movement(), self.get_moving_mobject_movement(function)]
            + [Animation(f_mob) for f_mob in self.foreground_mobjects]
            + list(added_anims)
        )
        self.play(*anims, **kwargs)

    def apply_matrix(self, matrix, path_arc=0, **kwargs):
        M = np.array(matrix, dtype=float)
        self.apply_function(lambda p: np.array([*(M @ p[:2]), p[2]]), path_arc=path_arc, **kwargs)


def caption(tex, font_size=34, color=WHITE):
    """A MathTex label on a dark box, drawn above the moving grid (never transformed)."""
    m = MathTex(tex, font_size=font_size, color=color)
    m.add_background_rectangle(opacity=0.85, buff=0.12)
    m.set_z_index(10)
    return m


def text_caption(text, font_size=30, color=WHITE):
    m = Tex(text, font_size=font_size, color=color)
    m.add_background_rectangle(opacity=0.85, buff=0.12)
    m.set_z_index(10)
    return m


def fmt(x):
    """3 → '3', 0.5 → '\\tfrac{1}{2}', -1.5 → '-\\tfrac{3}{2}' (halves/thirds as fractions)."""
    from fractions import Fraction
    f = Fraction(x).limit_denominator(12)
    if f.denominator == 1:
        return str(f.numerator)
    sign = "-" if f < 0 else ""
    return rf"{sign}\tfrac{{{abs(f.numerator)}}}{{{f.denominator}}}"


def mat(M):
    """LaTeX bmatrix for a 2D list/array."""
    rows = [" & ".join(fmt(v) for v in row) for row in np.array(M, dtype=float)]
    return r"\begin{bmatrix}" + r" \\ ".join(rows) + r"\end{bmatrix}"


def aug(M, b):
    """LaTeX augmented matrix [M | b]."""
    M = np.array(M, dtype=float)
    cols = "c" * M.shape[1]
    rows = [" & ".join(fmt(v) for v in row) + " & " + fmt(bi) for row, bi in zip(M, b)]
    return r"\left[\begin{array}{" + cols + "|c}" + r" \\ ".join(rows) + r"\end{array}\right]"


def signed_area(polygon):
    """Signed area of a (possibly transformed) polygon: negative once its orientation is flipped."""
    v = polygon.get_vertices()[:, :2]
    x, y = v[:, 0], v[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def live_readout(label, value_fn, font_size=36, decimals=2, color=WHITE, scene=None):
    """'label = 1.23' that recomputes every frame (e.g. the area of a square while the plane moves).

    DecimalNumber rebuilds its digit mobjects on every set_value, and new digits don't inherit the
    z-index (they'd sit under the box) or, in a ThreeDScene, the fixed-in-frame status (they'd be drawn
    in 3D space). The updater re-applies the z-index; pass `scene` for 3D so the digits are re-pinned.
    """
    lab = MathTex(label + "=", font_size=font_size, color=color)
    num = DecimalNumber(value_fn(), num_decimal_places=decimals, font_size=font_size, color=color)
    num.next_to(lab, RIGHT, buff=0.12)
    # fixed-size box sized for the widest value, drawn underneath (a box rebuilt every frame ends up on top)
    widest = DecimalNumber(-88.88, num_decimal_places=decimals, font_size=font_size).next_to(lab, RIGHT, buff=0.12)
    bg = BackgroundRectangle(VGroup(lab, widest), fill_opacity=0.85, buff=0.12)
    bg.set_z_index(9)
    lab.set_z_index(10)
    num.set_z_index(10)
    def update(m):
        m.set_value(value_fn())
        m.next_to(lab, RIGHT, buff=0.12)
        m.set_z_index(10)

    num.add_updater(update)
    if isinstance(scene, ThreeDScene):
        def repin(dt):
            if any(num in m.get_family() for m in scene.mobjects):  # once the readout is on screen
                scene.add_fixed_in_frame_mobjects(*num.get_family())

        scene.add_updater(repin)
    return VGroup(bg, lab, num)


def live_matrix(label, value_fn, font_size=36, decimals=2, scene=None, h_buff=1.3, equals=True):
    """'label = [matrix]' whose entries recompute every frame (e.g. (1 - t) I + t A while a shape morphs).

    The brackets and cell positions come from a template sized for '-0.00' entries, so the matrix
    doesn't jitter as values change. Same z-index / 3D re-pinning care as live_readout.
    """
    M0 = np.array(value_fn(), dtype=float)
    n, m = M0.shape
    widest = "-" + "8" * 1 + ("." + "8" * decimals if decimals else "")
    tmpl = Matrix([[widest] * m for _ in range(n)], element_to_mobject=lambda s: MathTex(s, font_size=font_size),
                  h_buff=h_buff, v_buff=0.65, bracket_h_buff=0.15)
    lab = MathTex(label + ("=" if equals else ""), font_size=font_size).next_to(tmpl, LEFT, buff=0.15)
    cells = [e.get_center() for e in tmpl.get_entries()]
    nums = VGroup(*[DecimalNumber(v, num_decimal_places=decimals, font_size=font_size) for v in M0.flatten()])
    for num, c in zip(nums, cells):
        num.move_to(c)
    brackets = tmpl.get_brackets()
    bg = BackgroundRectangle(VGroup(lab, tmpl), fill_opacity=0.85, buff=0.12).set_z_index(9)
    VGroup(lab, brackets).set_z_index(10)
    nums.set_z_index(10)
    group = VGroup(bg, lab, brackets, nums)

    def update(g):
        vals = np.array(value_fn(), dtype=float).flatten()
        for num, v, c in zip(g, vals, cells):
            num.set_value(0.0 if abs(v) < 0.5 * 10 ** -decimals else v)  # no "-0.00"
            num.move_to(c + (group.get_center() - centre0))
            num.set_z_index(10)

    centre0 = group.get_center()
    nums.add_updater(update)
    if isinstance(scene, ThreeDScene):
        def repin(dt):
            if any(nums in mob.get_family() for mob in scene.mobjects):
                scene.add_fixed_in_frame_mobjects(*nums.get_family())

        scene.add_updater(repin)
    return group


def trail(point_fn, color, width=3, fade=1.8):
    """A fading motion trail behind a moving point (e.g. a vector tip)."""
    return TracedPath(point_fn, stroke_color=color, stroke_width=width, dissipating_time=fade, stroke_opacity=[0, 1])


def title_card(scene, title, subtitle=None, hold=0.8):
    """Short intro: the scene's idea in big type, then it clears for the animation."""
    t = Tex(title, font_size=60)
    g = VGroup(t)
    if subtitle:
        g.add(Tex(subtitle, font_size=34, color=GREY_B))
    g.arrange(DOWN, buff=0.3)
    bg = BackgroundRectangle(g, fill_opacity=0.9, buff=0.35)
    card = VGroup(bg, g).set_z_index(20)
    if isinstance(scene, ThreeDScene):
        scene.add_fixed_in_frame_mobjects(card)
        scene.remove(card)
    scene.play(FadeIn(bg), Write(t), *( [FadeIn(g[1], shift=UP * 0.2)] if subtitle else []), run_time=1.2)
    scene.wait(hold)
    scene.play(FadeOut(card, shift=UP * 0.3), run_time=0.6)


def aug_matrix(M, b, highlight=None, font_size=36, tex_rows=None):
    """Augmented matrix [M | b] as a Manim Matrix (entries can morph between steps), optionally
    highlighting one row (the row a row operation just changed). `tex_rows` replaces the entries of
    some rows with LaTeX strings, e.g. {1: ["3/3", "12/3", "3/3"]} to show a row operation in progress."""
    M = np.array(M, dtype=float)
    rows = [[fmt(v) for v in row] + [fmt(bi)] for row, bi in zip(M, b)]
    for r, texs in (tex_rows or {}).items():
        rows[r] = texs
    # columns wide enough for the widest entry (written-out arithmetic like 1/2(3 - 1) is wide)
    widest = max(MathTex(e, font_size=font_size).width for row in rows for e in row)
    m = Matrix(rows, element_to_mobject=lambda s: MathTex(s, font_size=font_size), h_buff=max(1.45, widest + 0.55), v_buff=0.75,
               bracket_h_buff=0.15)
    ents = m.get_entries()
    n = M.shape[1]
    x = (ents[n - 1].get_right()[0] + ents[n].get_left()[0]) / 2
    bar = Line([x, m.get_top()[1] - 0.12, 0], [x, m.get_bottom()[1] + 0.12, 0], stroke_width=2)
    m.add(bar)
    if highlight is not None:
        m.get_rows()[highlight].set_color(YELLOW)
    return m


class EliminationScene(LTScene):
    """Gauss-Jordan elimination as geometry: enter the plane of A, then apply each row operation E
    to the plane. The orange vector is b = A x; each row operation sends it to E b, so it reaches the
    solution x exactly when the grid has straightened out to the identity. Subclasses set A, X, STEPS and the text.

    STEPS: [(E, op_label, result_label, op_tex, changed_row)]: each row operation is two discrete
           beats (the operation written into the row, then the result), then E moves the plane.
           Labels may be (text, color).
    UNIT:  scene units per plane unit (zoom out for big numbers); GRID: plane line spacing.
    """
    A = np.eye(2)
    X = np.zeros(2)
    STEPS = []
    TITLE = "Gauss-Jordan elimination"
    SUBTITLE = None
    UNIT = 1.0
    GRID = 1
    BASIS = 1.0
    FINAL_LABEL = None  # optional title for the last panel (e.g. the post's Step 7)

    def __init__(self, **kwargs):
        if self.UNIT != 1.0:
            half_x, half_y = 7.2 / self.UNIT, 4.1 / self.UNIT
            kw = dict(x_range=[-2 * half_x, 2 * half_x, self.GRID], y_range=[-2 * half_y, 2 * half_y, self.GRID],
                      x_length=4 * half_x * self.UNIT, y_length=4 * half_y * self.UNIT, faded_line_ratio=1)
            LTScene.__init__(self, show_coordinates=False, show_basis_vectors=False,
                             background_plane_kwargs=kw, foreground_plane_kwargs=kw, **kwargs)
        else:
            LTScene.__init__(self, **kwargs)

    def p(self, x, y):
        return np.array([x * self.UNIT, y * self.UNIT, 0])

    @staticmethod
    def place_label(label, tip):
        """Beside the arrow tip, on the side away from the shaft, and kept inside the frame."""
        d = tip / (np.linalg.norm(tip) or 1)
        # the side that stays clear if the label has to slide back along the shaft (left, at the frame edge):
        # above an up-pointing vector, below a down-pointing one
        normal = np.array([-d[1], d[0], 0]) if d[1] >= 0 else np.array([d[1], -d[0], 0])
        label.next_to(tip, normal + 0.6 * d, buff=0.12)
        right = config.frame_width / 2 - 0.2
        if label.get_right()[0] > right:
            label.shift(LEFT * (label.get_right()[0] - right))
        return label

    @staticmethod
    def row_tex(A, b, r):
        return r"(" + r",\ ".join(fmt(v) for v in A[r]) + r" \mid " + fmt(b[r]) + ")"

    @staticmethod
    def entry_exprs(E, A, b, r):
        """The changed row's entries written as the arithmetic of the row operation, the way the post
        writes them: R2/3 -> '3/3', '12/3'; R2 - R1 -> '4-3'; R1 - 3R2 -> '3-3', '15+42'."""
        from fractions import Fraction
        E = np.array(E, dtype=float)
        Ab = np.column_stack([A, b])
        others = [j for j in range(len(E)) if j != r and abs(E[r, j]) > 1e-12]
        c = E[r, r]
        out = []
        for col in range(Ab.shape[1]):
            v = Ab[r, col]
            if not others:                                   # scaling: v/k or c*v
                f = Fraction(c).limit_denominator(12)
                out.append(rf"{fmt(v)}/{f.denominator}" if f.numerator == 1 and f.denominator > 1
                           else rf"{fmt(c)}\cdot {fmt(v)}" if v >= 0 else rf"{fmt(c)}\cdot ({fmt(v)})")
                continue
            t = sum(E[r, j] * Ab[j, col] for j in others)    # what gets added to this entry
            if abs(c - 1) < 1e-12:
                out.append(fmt(v) if abs(t) < 1e-12 else rf"{fmt(v)} {'+' if t > 0 else '-'} {fmt(abs(t))}")
            else:                                            # e.g. 1/2 (R1 - R2): factor out c
                inner = fmt(v) if abs(t) < 1e-12 else rf"{fmt(v)} {'+' if t > 0 else '-'} {fmt(abs(t / c))}"
                out.append(rf"{fmt(c)}({inner})")
        return out

    def construct(self):
        title_card(self, self.TITLE, self.SUBTITLE)
        s = self.BASIS
        if self.UNIT != 1.0:
            self.add_vector(self.p(s, 0), color=GREEN)
            self.add_vector(self.p(0, s), color=RED)
        sq = Polygon(self.p(0, 0), self.p(s, 0), self.p(s, s), self.p(0, s), color=YELLOW, fill_opacity=0.35, stroke_width=2)
        self.add_transformable_mobject(sq)
        self.add(sq)
        x = np.array(self.X, dtype=float)
        # b appears only once we are in the plane of A (showing x first would give the solution away).
        # It is a vector from the origin, moved (not transformed with the grid) so the arrow keeps its
        # shape; every row operation E sends it to E b, and on the identity plane it reads off x.
        vec = Arrow(ORIGIN, self.p(*(np.array(self.A, dtype=float) @ x)), buff=0, color=ORANGE, stroke_width=6,
                    max_tip_length_to_length_ratio=0.15).set_z_index(8)
        tip = vec.get_end
        det = live_readout(r"\det", lambda: signed_area(sq) / (s * self.UNIT) ** 2, font_size=34)
        det.to_corner(UR)
        A = np.array(self.A, dtype=float)
        b = A @ x
        panel_title = Tex("Step 0: augmented matrix", font_size=30)
        matrix = aug_matrix(A, b)
        panel = VGroup(panel_title, matrix).arrange(DOWN, aligned_edge=LEFT, buff=0.2).to_corner(DL)
        bg = BackgroundRectangle(panel, fill_opacity=0.85, buff=0.2).set_z_index(9)
        for m in (panel_title, matrix):
            m.set_z_index(10)
        self.play(FadeIn(bg), FadeIn(panel), FadeIn(det))
        self.apply_matrix(A, run_time=3, rate_func=smooth)
        bl = caption(rf"\vec b = ({fmt(b[0])},\ {fmt(b[1])})", color=ORANGE, font_size=28)
        self.play(GrowArrow(vec), run_time=1.0)
        self.add(trail(tip, ORANGE, width=3, fade=2.5))
        self.play(FadeIn(self.place_label(bl, tip())), run_time=0.6)
        self.wait(0.8)
        def title(label):
            text, col = label if isinstance(label, tuple) else (label, WHITE)
            return Tex(text, font_size=30, color=col).set_z_index(10)

        def place(t, m, extra=None):
            g = VGroup(t, m).arrange(DOWN, aligned_edge=LEFT, buff=0.2).to_corner(DL)
            new_bg = BackgroundRectangle(VGroup(g, *([extra] if extra else [])), fill_opacity=0.85, buff=0.2)
            return new_bg.set_z_index(9)

        for E, op_label, result_label, op, row in self.STEPS:
            E = np.array(E, dtype=float)
            # odd step: the row operation, written into the changed row (old numbers, the arithmetic)
            t1 = title(op_label)
            m1 = aug_matrix(A, b, highlight=row, tex_rows={row: self.entry_exprs(E, A, b, row)}).set_z_index(10)
            VGroup(t1, m1).arrange(DOWN, aligned_edge=LEFT, buff=0.2).to_corner(DL)
            op_tex = MathTex(op, font_size=32, color=YELLOW).next_to(m1, RIGHT, buff=0.35)
            op_tex.match_y(m1.get_rows()[row]).set_z_index(10)
            bg1 = place(t1, m1, op_tex)
            self.play(FadeOut(bl), Transform(bg, bg1), ReplacementTransform(panel_title, t1),
                      ReplacementTransform(matrix, m1), FadeIn(op_tex, shift=LEFT * 0.2), run_time=1.4)
            self.wait(2.0)
            # even step: the arithmetic done
            A, b = E @ A, E @ np.array(b, dtype=float)
            t2 = title(result_label)
            m2 = aug_matrix(A, b, highlight=row).set_z_index(10)
            VGroup(t2, m2).arrange(DOWN, aligned_edge=LEFT, buff=0.2).to_corner(DL)
            bg2 = place(t2, m2, op_tex)
            self.play(Transform(bg, bg2), ReplacementTransform(t1, t2), ReplacementTransform(m1, m2), run_time=1.2)
            self.wait(1.2)
            panel_title, matrix = t2, m2
            # and the same operation on the plane: b rides to its new place E b
            self.apply_matrix(E, run_time=2.5, rate_func=smooth,
                              added_anims=[vec.animate.put_start_and_end_on(ORIGIN, self.p(*b))])
            bl = caption(rf"\vec b = ({fmt(b[0])},\ {fmt(b[1])})", color=ORANGE, font_size=28)
            self.play(FadeIn(self.place_label(bl, tip())), FadeOut(op_tex), run_time=0.6)
            self.wait(1.0)
        if self.FINAL_LABEL:
            tf = title(self.FINAL_LABEL)
            mf = aug_matrix(A, b).set_z_index(10)
            VGroup(tf, mf).arrange(DOWN, aligned_edge=LEFT, buff=0.2).to_corner(DL)
            self.play(Transform(bg, place(tf, mf)), ReplacementTransform(panel_title, tf),
                      ReplacementTransform(matrix, mf), run_time=1.0)
            panel_title, matrix = tf, mf
        self.play(Flash(tip(), color=GREEN, flash_radius=0.5, num_lines=16), run_time=1.0)
        done = text_caption(self.DONE, 32, color=GREEN).to_edge(UP)
        self.play(FadeIn(done, shift=DOWN * 0.2), Circumscribe(matrix, color=GREEN))
        self.wait(2.5)
