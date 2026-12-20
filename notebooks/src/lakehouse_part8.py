# %% [markdown]
# # Private Cloud 8. Spark and Trino share one Kueue cohort
# The animation in Part 8 (Analytics, BI and Governance with Trino, Superset and DataHub): Spark and Trino share one
# Kueue cohort. Spark fills the Pis first and spills onto the 4090 machine; a Superset dashboard query makes KEDA scale
# Trino's workers, and Kueue hands Trino its share back by partially preempting the youngest Spark executors (never
# the driver). A notebook's Spark server, at Trino's priority in Spark's queue, gets in the same way; as KEDA scales
# Trino down, in two steps, the pipeline grows back. DataHub collects lineage and metadata from the rest of the stack.
#
# The notebook is modular: the building blocks, a scene class with the captions and the spotlight, the diagram (laid
# out, not animated), then one cell per beat of the story; the last cell plays the beats in order. Run the cells top
# to bottom, then the scene cell. Logos come from `assets/logos` (see SOURCES.md there).

# %% [markdown]
# ## Building blocks
# Pacing, colours, and the small pieces every beat uses: a component box with its logo, a CPU slot, a pod, an arrow.

# %% helper
import os
class PacedScene(Scene):
    """Slower pacing for reading: every animation and every pause runs SLOW times longer, so the whole video is
    the original played at 1/SLOW speed."""
    SLOW = 4 / 3               # = the original videos played at 0.75x

    def play(self, *anims, **kw):
        from manim.animation.animation import prepare_animation
        if "run_time" in kw:
            kw["run_time"] *= self.SLOW
        else:  # stretch each animation's own duration (Write, LaggedStart... pick theirs), never replace it
            anims = [prepare_animation(a) for a in anims]
            for a in anims:
                a.run_time *= self.SLOW
        super().play(*anims, **kw)
    # No wait() override: Manim's Scene.wait() is itself a play(Wait(...)), so play() already stretches pauses.


SPARK_C = ORANGE
TRINO_C = BLUE_C
KUEUE_C = PURPLE_B
HUB_C = GREEN_C
NB_C = PINK          # a notebook's Spark Connect server (JupyterHub), interactive priority in Spark's queue
FOCUS_Z = 10         # above the spotlight dim
CELL = 0.56          # one slot = 1 CPU
STEP = 0.68


# official logos (see SOURCES.md there): next to the notebook in the repo, else the build tree, else this Mac's checkout
LOGOS = next(p for p in (os.environ.get("LOGOS_DIR", ""), "assets/logos", "../../assets/logos",
                         os.path.expanduser("~/Documents/GitHub/blog-animations/assets/logos")) if p and os.path.isdir(p))


def logo(name, height):
    """An official project logo (SVG as vectors, PNG as an image), scaled to `height`."""
    path = os.path.join(LOGOS, name)
    m = ImageMobject(path) if name.endswith(".png") else SVGMobject(path)
    return m.scale_to_fit_height(height)


def row(*parts, buff=0.14):
    return Group(*parts).arrange(RIGHT, buff=buff)


def component(title, sub, pos, w, h, color, icon=None, icon_h=0.42, sub_icon=None):
    box = RoundedRectangle(width=w, height=h, corner_radius=0.18, color=color, stroke_width=3,
                           fill_color=color, fill_opacity=0.10).move_to(pos)
    head = Tex(title, font_size=30) if title else None
    head = row(*[m for m in (logo(icon, icon_h) if icon else None, head) if m is not None])
    subt = Tex(sub, font_size=18, color=GREY_B)
    lines = [head, subt]
    if sub_icon:  # a second sub line led by its own logo, e.g. (KEDA's logo, "scales 0-8 workers")
        lines.append(row(logo(sub_icon[0], 0.34), Tex(sub_icon[1], font_size=18, color=GREY_B), buff=0.08))
    txt = Group(*lines).arrange(DOWN, buff=0.05)
    txt.move_to(box).align_to(box, UP).shift(DOWN * 0.12)
    return Group(box, txt)


def slot(pos, color):
    return RoundedRectangle(width=CELL, height=CELL, corner_radius=0.07, color=color, stroke_width=2,
                            stroke_opacity=0.7).move_to(pos)


def pod(letter, color, pos, width=CELL, dashed=False):
    sq = RoundedRectangle(width=width - 0.06, height=CELL - 0.06, corner_radius=0.06, color=color,
                          fill_color=color, fill_opacity=0.85 if not dashed else 0.0, stroke_width=2)
    lab = Tex(letter, font_size=20, color=BLACK if not dashed else color)
    g = VGroup(sq, lab).move_to(pos)
    if dashed:
        g = VGroup(DashedVMobject(sq, num_dashes=14), lab)
    return g.set_z_index(FOCUS_Z)  # a new pod is what the current step is about


def flow(a, b, color=GREY_B, label=None, dashed=False, label_dir=RIGHT, buff=0.08):
    line = Arrow(a, b, buff=buff, stroke_width=3, color=color, max_tip_length_to_length_ratio=0.5,
                 tip_length=0.16)
    if dashed:
        line = VGroup(DashedLine(a, b, buff=buff, color=color, stroke_width=3, dash_length=0.12),
                      Arrow(a, b, buff=buff, stroke_width=0, color=color, tip_length=0.18).get_tip())
    if label is None:
        return line
    lab = Tex(label, font_size=20, color=color).next_to(line, label_dir, buff=0.1)
    return VGroup(line, lab)


# %% [markdown]
# ## Captions and the spotlight
# `say()` pauses the diagram: it dims everything, shows the point of the next step in big type for as long as it
# takes to read, then fades back with only that step's pieces lit (`focus`) and the rest dimmed behind a spotlight.

# %% helper
class SpotlightScene(PacedScene):
    """A paced scene with pause-card captions and a spotlight on the pieces each step is about."""

    def start(self):
        # the diagram spans y = -3.14 (storage) to 3.65 (Superset/DataHub): centre the camera on it
        self.camera.frame_center = np.array([0, 0.255, 0])
        self.spot = Rectangle(width=config.frame_width + 1, height=config.frame_height + 1, stroke_width=0,
                              fill_color=BLACK, fill_opacity=0.62).set_z_index(5).move_to(self.camera.frame_center)

    def say(self, text, focus=None, wait=None):
        """A caption card ("headline|second line"), then the spotlight on `focus`; focus=None clears it."""
        lines = text.split("|")
        head = Tex(lines[0], font_size=54)
        body = [Tex(l, font_size=38, color=GREY_A) for l in lines[1:]]
        card = VGroup(head, *body).arrange(DOWN, buff=0.3)
        dim = Rectangle(width=config.frame_width + 1, height=config.frame_height + 1, stroke_width=0,
                        fill_color=BLACK, fill_opacity=0.72).move_to(self.camera.frame_center)
        panel = RoundedRectangle(width=card.width + 1.0, height=card.height + 0.7, corner_radius=0.2,
                                 stroke_color=GREY_B, stroke_width=2, fill_color=BLACK, fill_opacity=0.95)
        card = VGroup(panel, card).move_to(self.camera.frame_center)
        VGroup(dim, card).set_z_index(30)
        words = len(text.replace("|", " ").split())
        self.play(FadeIn(dim), FadeIn(card, scale=0.96), run_time=0.45)
        self.wait(wait if wait is not None else 0.5 + 0.12 * words)
        for m in self.mobjects:                       # behind the card: the spotlight moves to this step's pieces
            if m not in (dim, card, self.spot):
                m.set_z_index(0)
        if focus:
            for m in focus:
                m.set_z_index(FOCUS_Z)
            if self.spot not in self.mobjects:
                self.add(self.spot)
        elif self.spot in self.mobjects:
            self.remove(self.spot)
        self.play(FadeOut(dim), FadeOut(card), run_time=0.4)


# %% [markdown]
# ## The diagram
# Every box, slot and arrow, laid out but not animated: the consumers (Superset, DataHub), the engines (Trino with
# KEDA, the Spark Operator), the Kueue cohort with its two ClusterQueues, the compute (the GPU node's 16 CPU split into
# Trino's 4 and Spark's 12, the Pis' 7) and the storage (RustFS with the Iceberg REST catalog). `build_diagram()`
# returns them in a namespace the beats share.

# %% helper
from types import SimpleNamespace


def cq_row(cohort_box, name, prio, quota, color, y):
    """One ClusterQueue line in the cohort box: a coloured dot, its name and priority, its quota."""
    dot = Dot(color=color, radius=0.09)
    a = Tex(name + r" $\cdot$ " + prio, font_size=22)
    b = Tex(quota, font_size=19, color=GREY_B)
    g = VGroup(a, b).arrange(DOWN, aligned_edge=LEFT, buff=0.05)
    return VGroup(dot, g).arrange(RIGHT, buff=0.18).move_to([0, y, 0]).align_to(cohort_box, LEFT).shift(RIGHT * 0.3)


def build_diagram():
    d = SimpleNamespace()
    # consumers and engines, in two rows: each row shares one centre line and one height
    TOP_Y, TOP_H, MID_Y, MID_H = 3.3, 1.08, 1.35, 1.75
    d.superset = component(r"Superset", r"dashboards", [-5.0, TOP_Y, 0], 3.3, TOP_H, TEAL_C, icon="superset.png",
                           icon_h=0.36)
    d.datahub = component(r"DataHub", r"lineage $\cdot$ catalog", [0, TOP_Y, 0], 3.6, TOP_H, HUB_C,
                          icon="datahub.svg", icon_h=0.4)
    d.trino = component(r"Trino", r"coordinator", [-5.0, MID_Y, 0], 3.3, MID_H, TRINO_C,
                        icon="trino-alt.svg", icon_h=0.42, sub_icon=("keda.png", r"KEDA scales 0--8 workers"))
    d.jhub = component(r"JupyterHub", r"Spark Connect $\cdot$ interactive (1000)", [5.0, TOP_Y, 0], 3.3, TOP_H, NB_C,
                       icon="jupyter.svg", icon_h=0.4)
    d.spark = component(r"Operator", r"pipelines, Dynamic Allocation", [5.0, MID_Y, 0], 3.3, MID_H, SPARK_C,
                        icon="spark.svg", icon_h=0.46)
    # the Kueue cohort
    d.cohort_box = RoundedRectangle(width=5.2, height=MID_H, corner_radius=0.18, color=KUEUE_C, stroke_width=3,
                                    fill_color=KUEUE_C, fill_opacity=0.10).move_to([0, MID_Y, 0])
    d.cohort_t = row(logo("kueue.svg", 0.4), Tex(r"Kueue cohort \texttt{lakehouse}", font_size=28)).next_to(
        d.cohort_box.get_top(), DOWN, 0.1)
    d.cq_trino = cq_row(d.cohort_box, r"\texttt{trino}", r"interactive (1000)", r"4090: 4 CPU", TRINO_C, MID_Y + 0.05)
    d.cq_spark = cq_row(d.cohort_box, r"\texttt{lakehouse}", r"batch (100)", r"Pis: 7 CPU, then 4090: 12 CPU", SPARK_C, MID_Y - 0.53)
    # compute: the GPU node and the Pis
    d.node = RoundedRectangle(width=6.4, height=2.05, corner_radius=0.18, color=GREY_B, stroke_width=2,
                              fill_color=GREY_E, fill_opacity=0.6).move_to([-3.45, -1.05, 0])
    d.node_t = row(logo("gpu-card.png", 0.3),
                   Tex(r"GPU node: flavor \texttt{4090} $\cdot$ 16 CPU", font_size=22), buff=0.12).next_to(
        d.node.get_top(), DOWN, 0.1)
    d.pis = RoundedRectangle(width=5.7, height=2.05, corner_radius=0.18, color=GREY_B, stroke_width=2,
                             fill_color=GREY_E, fill_opacity=0.6).move_to([3.75, -1.05, 0])
    d.pis_t = row(logo("pi-board.png", 0.3),
                  Tex(r"6 Raspberry Pis: flavor \texttt{pi-workers} $\cdot$ 7 CPU", font_size=22), buff=0.12).next_to(
        d.pis.get_top(), DOWN, 0.1)
    # 4090 slots: 2 rows of 8; the two left columns (4 CPU) are Trino's nominal share, the rest (12) Spark's
    g_pos = []
    for r, y in enumerate((-0.8, -1.52)):
        for c in range(8):
            g_pos.append(((c, r), np.array([d.node.get_x() + (c - 3.5) * STEP, y, 0])))
    d.trino_slots = [p for (c, r), p in g_pos if c < 2]
    d.g_at = {cr: p for cr, p in g_pos}                 # (column, row) -> position
    d.spark_slots = [p for (c, r), p in sorted(g_pos, key=lambda t: (t[0][0], t[0][1])) if c >= 2]
    d.g_slots = VGroup(*[slot(p, TRINO_C if c < 2 else SPARK_C) for (c, r), p in g_pos])
    d.pi_pos = [np.array([d.pis.get_x() + (i - 3) * STEP, -1.15, 0]) for i in range(7)]
    d.pi_slots = VGroup(*[slot(p, SPARK_C) for p in d.pi_pos])
    d.share = VGroup(Tex(r"Trino's 4", font_size=18, color=TRINO_C), Tex(r"Spark's 12", font_size=18, color=SPARK_C))
    d.share[0].move_to([d.node.get_x() - 3 * STEP, -1.95, 0])
    d.share[1].move_to([d.node.get_x() + 1.5 * STEP, -1.95, 0])
    # storage: RustFS and the one Iceberg REST catalog every engine goes through
    d.store = RoundedRectangle(width=12.6, height=0.72, corner_radius=0.18, color=YELLOW_D, stroke_width=3,
                               fill_color=YELLOW_D, fill_opacity=0.10).move_to([0, -2.78, 0])
    d.catalog = row(logo("iceberg-icon.png", 0.4), Tex(r"Iceberg REST catalog", font_size=24))
    d.store_t = Group(row(logo("rustfs.svg", 0.36), Tex(r"RustFS object store $+$", font_size=24), d.catalog),
                      Tex(r"\texttt{bronze} $\to$ \texttt{silver} $\to$ \texttt{gold}", font_size=24)).arrange(
        RIGHT, buff=0.5).move_to(d.store)
    # arrows: straight, both engines into the cohort at the same height, the cohort down to the compute
    d.sql = flow(d.superset[0].get_bottom(), d.trino[0].get_top(), TEAL_C, r"SQL", label_dir=RIGHT)
    y_q = (d.cq_trino.get_y() + d.cq_spark.get_y()) / 2
    d.to_q_t = flow([d.trino[0].get_right()[0], y_q, 0], [d.cohort_box.get_left()[0], y_q, 0], TRINO_C)
    d.to_q_s = flow([d.spark[0].get_left()[0], y_q, 0], [d.cohort_box.get_right()[0], y_q, 0], SPARK_C)
    y_top, y_bot = d.cohort_box.get_bottom()[1], d.node.get_top()[1]
    d.to_q_n = flow(d.jhub[0].get_bottom(), d.spark[0].get_top(), NB_C, buff=0.03)   # a SparkApplication per user
    d.admit = VGroup(flow([-1.6, y_top, 0], [-1.6, y_bot, 0], KUEUE_C), flow([1.8, y_top, 0], [1.8, y_bot, 0], KUEUE_C))
    d.admit_l = Tex(r"admits pods", font_size=19, color=KUEUE_C).move_to([0, (y_top + y_bot) / 2, 0])
    d.rw = VGroup(flow([-3.45, -2.08, 0], [-3.45, -2.42, 0], YELLOW_D, buff=0.0),
                  flow([3.75, -2.08, 0], [3.75, -2.42, 0], YELLOW_D, buff=0.0))
    d.rw_l = Tex(r"read / write Iceberg tables", font_size=19, color=YELLOW_D).move_to([0.15, -2.25, 0])
    d.lineage = flow(d.spark[0].get_left() + UP * 0.72, d.datahub[0].get_right() + DOWN * 0.05, HUB_C,
                     r"Spark lineage", dashed=True, label_dir=UP)
    # DataHub pulls metadata itself (ingestion connectors for Superset, Trino and the Iceberg catalog): a self-loop
    hl = d.datahub[0].get_left()
    d.ingest = CurvedArrow(hl + UP * 0.28, hl + DOWN * 0.28, angle=TAU * 0.55, color=HUB_C, stroke_width=3,
                           tip_length=0.16)
    d.ingest_l = Tex(r"connectors pull Superset $\cdot$ Trino $\cdot$ Iceberg", font_size=17, color=HUB_C).move_to(
        d.datahub[0]).align_to(d.datahub[0], DOWN).shift(UP * 0.1)
    return d


# %% [markdown]
# ## Beat 1: the layout
# The first frame is the storage Part 7 built (RustFS and its Iceberg REST catalog); then compute, then the cohort with its two queues, then the engines and the consumers (JupyterHub's
# notebooks start Spark through the Spark Operator, like the pipelines).

# %% helper
def beat_layout(s, d):
    # the first frame is Part 7's foundation, already built: RustFS with its Iceberg REST catalog
    s.add(d.store, d.store_t)
    s.wait(1.2)
    s.play(LaggedStart(FadeIn(d.node), FadeIn(d.node_t), FadeIn(d.pis), FadeIn(d.pis_t), lag_ratio=0.15), run_time=1.3)
    s.play(FadeIn(d.g_slots, lag_ratio=0.03), FadeIn(d.pi_slots, lag_ratio=0.05), FadeIn(d.share), run_time=1.0)
    s.play(FadeIn(d.cohort_box), FadeIn(d.cohort_t), run_time=0.8)
    s.play(FadeIn(d.cq_trino, shift=RIGHT * 0.2), FadeIn(d.cq_spark, shift=RIGHT * 0.2), run_time=0.8)
    s.say(r"One cohort, two queues|Trino: interactive (1000) $\cdot$ Spark: batch (100)",
          [d.cohort_box, d.cohort_t, d.cq_trino, d.cq_spark, d.g_slots, d.pi_slots, d.share])
    s.play(FadeIn(d.trino), FadeIn(d.spark), FadeIn(d.superset), FadeIn(d.datahub), FadeIn(d.jhub), run_time=1.0)


# %% [markdown]
# ## Beat 2: the data flow
# Superset queries Trino, both engines go through Kueue to the compute and read and write the same Iceberg tables
# through one REST catalog. (DataHub's lineage comes last, in beat 8, so the middle stays on Kueue.)

# %% helper
def beat_data_flow(s, d):
    s.say(r"Superset queries Trino; Spark builds the tables|All engines share one Iceberg REST catalog",
          [d.superset, d.trino, d.spark, d.jhub, d.to_q_n, d.sql, d.to_q_t, d.to_q_s, d.admit, d.admit_l, d.store, d.store_t, d.rw, d.rw_l])
    s.play(GrowArrow(d.sql[0]) if isinstance(d.sql[0], Arrow) else Create(d.sql[0]), FadeIn(d.sql[1]), run_time=0.7)
    s.play(GrowArrow(d.to_q_t), GrowArrow(d.to_q_s), GrowArrow(d.to_q_n), run_time=0.7)
    s.play(*[GrowArrow(a) for a in d.admit], FadeIn(d.admit_l), run_time=0.7)
    s.play(*[GrowArrow(a) for a in d.rw], FadeIn(d.rw_l), run_time=0.7)
    ring = SurroundingRectangle(d.catalog, color=YELLOW, buff=0.1, corner_radius=0.12, stroke_width=4).set_z_index(FOCUS_Z + 1)
    s.play(Create(ring), d.catalog[1].animate.set_color(YELLOW), run_time=0.6)
    for _ in range(2):  # pulse the ring
        s.play(ring.animate.set_stroke(width=8), run_time=0.3)
        s.play(ring.animate.set_stroke(width=4), run_time=0.3)
    s.play(FadeOut(ring), d.catalog[1].animate.set_color(WHITE), run_time=0.5)


# %% [markdown]
# ## Beat 3: Spark fills the cluster
# A pipeline's driver, then Dynamic Allocation growing its executors 1, 2, 4, 6 on the Pis; with the Pis full, two
# more pipelines land on the GPU node, and the second borrows 2 CPU of Trino's idle share.

# %% helper
def sub(letter, app):
    """A pod's label: its role (D driver, E executor) with its application's number as a subscript."""
    return rf"{letter}$_{{{app}}}$"


def grow(s, slots, k=0, run_time=0.5, app=1):
    """A driver, then executors in Dynamic Allocation's steps (1, 1, 2, 2), in `slots` from index k."""
    n_app, app = app, [pod(sub("D", app), SPARK_C, slots[k])]
    s.play(FadeIn(app[0], scale=0.6), run_time=run_time)
    for n in (1, 1, 2, 2):
        new = [pod(sub("E", n_app), SPARK_C, slots[k + len(app) + i]) for i in range(n)]
        app += new
        s.play(LaggedStart(*[FadeIn(p, scale=0.6) for p in new], lag_ratio=0.2), run_time=run_time)
    return app


def beat_spark_fills(s, d):
    s.say(r"A Spark pipeline starts|Executors grow 1 $\to$ 2 $\to$ 4 $\to$ 6", [d.spark, d.to_q_s, d.cq_spark, d.pis, d.pis_t, d.pi_slots])
    d.app_a = grow(s, d.pi_pos, app=1)
    s.play(Indicate(d.pis, color=SPARK_C, scale_factor=1.02), run_time=0.6)
    s.say(r"Pis full|More pipelines spill onto the 4090",
          [d.pis, d.pis_t, d.pi_slots, *d.app_a, d.node, d.node_t, d.g_slots, d.share, d.admit, d.admit_l])
    # app 2 takes the right of Spark's 12; app 3 the left, next to Trino's share, and borrows Trino's 2 idle CPU
    # (the top row of Trino's slots), so all of app 3 stays together. Its later executors sit to the left (borrowed)
    # and to the right (the ones the notebook takes in beat 6).
    at = d.g_at
    slots2 = [at[cr] for cr in ((4, 1), (5, 0), (5, 1), (6, 0), (6, 1), (7, 0), (7, 1))]
    slots3 = [at[cr] for cr in ((2, 0), (2, 1), (3, 0), (3, 1), (4, 0), (1, 0), (0, 0))]
    d.apps = [grow(s, slots2, 0, 0.4, app=2), grow(s, slots3, 0, 0.4, app=3)]
    d.borrowed = d.apps[1][-2:]
    box = SurroundingRectangle(VGroup(*d.borrowed), color=TRINO_C, buff=0.06, corner_radius=0.08).set_z_index(FOCUS_Z)
    s.say(r"Spark borrows Trino's idle CPU", [d.node, d.node_t, d.g_slots, d.share, *d.apps[0], *d.apps[1]])
    s.play(Create(box), run_time=0.6)
    s.play(FadeOut(box), run_time=0.3)


# %% [markdown]
# ## Beat 4: a dashboard query
# Superset sends a query; KEDA asks for 8 Trino workers (0.5 CPU each, Trino's 4 CPU). They wait, gated, until Kueue
# admits them; the first four fit in Trino's idle 2 CPU.

# %% helper
def beat_dashboard_query(s, d):
    pulse = Dot(color=TEAL_C, radius=0.1).set_z_index(FOCUS_Z).move_to(d.superset[0].get_bottom())
    s.say(r"A dashboard query|KEDA asks for 8 Trino workers", [d.superset, d.sql, d.trino, d.to_q_t, d.cq_trino])
    s.play(MoveAlongPath(pulse, Line(d.superset[0].get_bottom(), d.trino[0].get_top())), run_time=0.7)
    s.play(FadeOut(pulse), run_time=0.2)
    half = CELL / 2
    w_pos = []                                          # workers 0-3 take Trino's idle slots, 4-7 the borrowed two
    for p in d.trino_slots[2:] + d.trino_slots[:2]:
        w_pos += [p + LEFT * half / 2, p + RIGHT * half / 2]
    wait_pos = [np.array([-5.0 + (i - 3.5) * 0.36, 0.8, 0]) for i in range(8)]
    d.pending = [pod("W", TRINO_C, p, width=half + 0.04, dashed=True) for p in wait_pos]
    s.play(LaggedStart(*[FadeIn(p, shift=DOWN * 0.15) for p in d.pending], lag_ratio=0.1), run_time=0.8)
    d.workers = [pod("W", TRINO_C, p, width=half + 0.04) for p in w_pos]
    s.say(r"4 fit in Trino's idle CPU", [d.trino, *d.pending, d.node, d.node_t, d.g_slots, d.share])
    s.play(*[ReplacementTransform(d.pending[i], d.workers[i]) for i in range(4)], run_time=0.9)
    s.wait(0.4)


# %% [markdown]
# ## Beat 5: partial preemption
# The other four need the CPU Spark borrowed, and Trino outranks Spark: Kueue reclaims it by evicting the youngest
# executors only (never the driver). Spark decommissions them first (`spark.decommission.enabled` with
# `spark.storage.decommission.enabled`): it migrates their shuffle blocks to the executors that stay, so finished map
# output is kept rather than recomputed. Migration is best effort: blocks still unmigrated when the pod's grace period
# ends are recomputed. The replacements wait, gated, while Trino answers the query.

# %% helper
def beat_partial_preemption(s, d):
    s.say(r"4 need the borrowed CPU|Kueue reclaims it: Trino outranks Spark",
          [d.cohort_box, d.cohort_t, d.cq_trino, d.cq_spark, d.trino, *d.pending, *d.workers[:4], *d.borrowed,
           d.node, d.g_slots, d.share])
    s.play(Indicate(d.cq_trino, color=TRINO_C), run_time=0.7)
    victims = d.borrowed
    marks = [SurroundingRectangle(v, color=YELLOW, buff=0.05, corner_radius=0.08).set_z_index(FOCUS_Z) for v in victims]
    s.play(*[Create(m) for m in marks], Indicate(d.apps[1][0], color=GREEN, scale_factor=1.15), run_time=0.8)
    s.say(r"Partial preemption|Youngest executors go; the driver stays",
          [d.node, d.node_t, d.g_slots, d.share, *d.apps[1], *marks, *d.workers[:4], *d.pending[4:]])
    s.say(r"Decommission first|Shuffle blocks move to surviving executors",
          [d.node, d.node_t, d.g_slots, *d.apps[1], *marks, *d.workers[:4], *d.pending[4:]])
    survivors = d.apps[1][1:-2]
    blocks = [(Square(0.1, color=YELLOW, fill_opacity=1, stroke_width=0).move_to(v.get_center()).set_z_index(FOCUS_Z + 1), t)
              for v in victims for t in survivors[:3]]
    # the label sits where the node's title is (no room below: Trino's workers), the title steps aside meanwhile
    tag = Tex(r"shuffle blocks $\rightarrow$ surviving executors", font_size=22, color=YELLOW).set_z_index(FOCUS_Z + 1)
    tag.move_to(d.node_t).align_to(VGroup(*victims), LEFT)
    s.add(*[b for b, _ in blocks])
    s.play(FadeOut(d.node_t), FadeIn(tag), run_time=0.4)
    s.play(LaggedStart(*[b.animate.move_to(t.get_center()) for b, t in blocks], lag_ratio=0.12), run_time=1.6)
    s.play(*[FadeOut(b) for b, _ in blocks], *[FadeOut(m) for m in marks], *[FadeOut(v, scale=0.5) for v in victims],
           FadeOut(tag), FadeIn(d.node_t), run_time=0.7)
    # Spark's docs: decommission migrates shuffle (and RDD) blocks "best effort"; blocks still unmigrated when the
    # pod is killed (grace period 120 s here, no fallback storage) are recomputed, so the claim is about migrated ones
    s.say(r"Finished work is kept|Migrated shuffle blocks aren't recomputed",
          [d.node, d.node_t, d.g_slots, *survivors, d.apps[1][0], *d.workers[:4], *d.pending[4:]])
    s.play(*[ReplacementTransform(d.pending[i], d.workers[i]) for i in range(4, 8)], run_time=0.9)
    # Dynamic Allocation still wants those executors back: their replacements stay gated in the Spark box
    # (a row of four: the notebook's preemption adds two more in beat 6)
    d.gated_pos = [np.array([4.1 + i * 0.6, 0.8, 0]) for i in range(4)]
    d.gated = [pod(sub("E", 3), SPARK_C, d.gated_pos[i], dashed=True) for i in range(2)]
    d.gated_l = Tex(r"gated", font_size=18, color=SPARK_C).set_z_index(FOCUS_Z).next_to(VGroup(*d.gated), UP, 0.08)
    s.play(*[FadeIn(g, shift=DOWN * 0.15) for g in d.gated], FadeIn(d.gated_l), run_time=0.6)
    s.say(r"Trino runs 8 workers|Spark's replacements wait, gated",
          [d.trino, *d.workers, d.node, d.node_t, d.g_slots, d.spark, *d.gated, d.gated_l])
    ans = Dot(color=TEAL_C, radius=0.1).set_z_index(FOCUS_Z).move_to(d.trino[0].get_top())
    s.play(MoveAlongPath(ans, Line(d.trino[0].get_top(), d.superset[0].get_bottom())), run_time=0.7)
    s.play(Flash(d.superset[0].get_center(), color=TEAL_C, line_length=0.3), FadeOut(ans), run_time=0.5)


# %% [markdown]
# ## Beat 6: a notebook starts Spark
# JupyterHub creates the user's Spark Connect server, a SparkApplication the Spark Operator runs like any other, in
# Spark's ClusterQueue (`lakehouse`) but at Trino's priority (interactive, 1000). The queue preempts within itself
# (`withinClusterQueue: LowerPriority`), so the notebook waits only while Kueue makes room: its application is
# suspended for a moment, and in one decision Kueue takes app 3's youngest executor (down to its floor of 3) and app
# 2's youngest, decommissioned like before, and admits the notebook's driver and executor in their place. Trino keeps
# all 8 workers throughout.

# %% helper
def beat_notebook_starts(s, d):
    s.say(r"A notebook starts Spark|It outranks the pipeline in their shared queue",
          [d.jhub, d.to_q_n, d.spark, d.to_q_s, d.cohort_box, d.cohort_t, d.cq_spark])
    pulse = Dot(color=NB_C, radius=0.1).set_z_index(FOCUS_Z).move_to(d.jhub[0].get_bottom())
    s.play(MoveAlongPath(pulse, Line(d.jhub[0].get_bottom(), d.spark[0].get_top())), run_time=0.5)
    a, b = d.to_q_s.get_start(), d.to_q_s.get_end()
    s.play(pulse.animate.move_to(a), run_time=0.3)
    s.play(MoveAlongPath(pulse, Line(a, b)), run_time=0.5)
    s.play(FadeOut(pulse), Indicate(d.cq_spark, color=NB_C), run_time=0.7)
    # for a moment the notebook's app is suspended: its Workload waits while Kueue makes room (no pods yet)
    nb_wait = [pod(sub(l, 4), NB_C, d.gated_pos[2 + i], dashed=True) for i, l in enumerate("DE")]
    nb_wait_l = Tex(r"suspended", font_size=18, color=NB_C).set_z_index(FOCUS_Z).next_to(VGroup(*nb_wait), UP, 0.08)
    s.play(*[FadeIn(p, shift=DOWN * 0.15) for p in nb_wait], FadeIn(nb_wait_l), run_time=0.6)
    s.say(r"Suspended, for a moment|Kueue makes room before it admits the notebook",
          [d.spark, *nb_wait, nb_wait_l, *d.gated, d.gated_l, d.cohort_box, d.cohort_t, d.cq_spark])
    # one decision, two pipelines (measured, run 5): app 3, the youngest, gives what it has above its floor of 3
    # executors, its youngest one; app 2 gives the rest, its own youngest
    victims = [d.apps[1][4], d.apps[0][-1]]
    keeps = [d.apps[1][1:3], d.apps[0][1:3]]
    marks = [SurroundingRectangle(v, color=YELLOW, buff=0.05, corner_radius=0.08).set_z_index(FOCUS_Z) for v in victims]
    s.say(r"Partial preemption, across pipelines|App 3 gives 1, down to its floor of 3; app 2 gives 1",
          [d.node, d.node_t, d.g_slots, d.share, *d.apps[1][:5], *d.apps[0], *marks, d.spark, *d.gated, d.gated_l,
           *nb_wait, nb_wait_l])
    s.play(*[Create(m) for m in marks], Indicate(d.apps[1][0], color=GREEN, scale_factor=1.15),
           Indicate(d.apps[0][0], color=GREEN, scale_factor=1.15), run_time=0.8)
    blocks = [(Square(0.1, color=YELLOW, fill_opacity=1, stroke_width=0).move_to(v.get_center()).set_z_index(FOCUS_Z + 1), t)
              for v, keep in zip(victims, keeps) for t in keep]
    s.add(*[b for b, _ in blocks])
    s.play(LaggedStart(*[b.animate.move_to(t.get_center()) for b, t in blocks], lag_ratio=0.15), run_time=1.2)
    s.play(*[FadeOut(b) for b, _ in blocks], *[FadeOut(m) for m in marks], *[FadeOut(v, scale=0.5) for v in victims],
           run_time=0.7)
    # admitted: the notebook's pods take the freed slots, and the pipeline's two replacements join the gated row
    d.nb = [pod(sub(l, 4), NB_C, v.get_center()) for l, v in zip("DE", victims)]
    s.play(FadeOut(nb_wait_l), *[ReplacementTransform(nb_wait[i], d.nb[i]) for i in range(2)], run_time=0.9)
    more = [pod(sub("E", 3), SPARK_C, d.gated_pos[2], dashed=True), pod(sub("E", 2), SPARK_C, d.gated_pos[3], dashed=True)]
    s.play(*[FadeIn(g, shift=DOWN * 0.15) for g in more], d.gated_l.animate.next_to(VGroup(*d.gated, *more), UP, 0.08),
           run_time=0.6)
    d.gated += more
    s.say(r"The notebook is admitted|Each pipeline waits for its own executors: 3 of app 3's, 1 of app 2's",
          [d.jhub, d.node, d.node_t, d.g_slots, *d.nb, *d.apps[1][:4], *d.apps[0][:-1], d.spark, *d.gated, d.gated_l])


# %% [markdown]
# ## Beat 7: Trino scales down, in two steps
# Each pipeline asks for its lost executors back as its own workload slice, admitted only whole: app 3's for 3, app
# 2's for 1. Fewer queries: KEDA holds 4 of Trino's 8 workers, and the 2 CPU that frees fit app 2's slice but not app
# 3's. Then the dashboard goes idle, KEDA scales Trino to zero, and app 3's 3 come back together while the notebook
# keeps running. (Measured on the cluster, 2026-12-20: homelab-k8s-upgrade/lakehouse/blog/simulation-2026-12-20/.)

# %% helper
def beat_idle(s, d):
    s.say(r"Fewer queries|KEDA holds 4 of 8 Trino workers", [d.trino, d.superset, d.sql, *d.workers, d.node, d.node_t, d.g_slots, d.share])
    s.play(LaggedStart(*[FadeOut(w, scale=0.5) for w in d.workers[4:]], lag_ratio=0.1), run_time=0.8)
    e2 = pod(sub("E", 2), SPARK_C, d.trino_slots[0])
    s.play(ReplacementTransform(d.gated[3], e2), d.gated_l.animate.next_to(VGroup(*d.gated[:3]), UP, 0.08), run_time=0.9)
    s.play(*[Indicate(g, color=SPARK_C, scale_factor=1.1) for g in d.gated[:3]], run_time=0.8)
    s.say(r"App 2's executor fits|App 3 asks for its 3 back at once: not yet",
          [d.spark, *d.gated[:3], d.gated_l, d.node, d.node_t, d.g_slots, d.share, e2, *d.workers[:4], *d.apps[1][:4], *d.nb])
    s.say(r"Dashboard idle|KEDA scales Trino to zero", [d.trino, d.superset, d.sql, *d.workers[:4], d.node, d.node_t, d.g_slots, d.share])
    s.play(LaggedStart(*[FadeOut(w, scale=0.5) for w in d.workers[:4]], lag_ratio=0.1), run_time=0.8)
    back = [pod(sub("E", 3), SPARK_C, d.trino_slots[1 + i]) for i in range(3)]
    s.play(FadeOut(d.gated_l), *[ReplacementTransform(d.gated[i], back[i]) for i in range(3)], run_time=1.0)
    s.say(r"Spark grows back|App 3's 3 executors return together", [d.spark, d.cq_spark, d.node, d.node_t, d.g_slots, d.share,
                                                                    *d.apps[1][:4], *back, e2, *d.nb])
    s.say(r"Trino and the notebook get their CPU in minutes|The pipelines lose executors, not their runs")


# %% [markdown]
# ## Beat 8: DataHub
# Last, apart from the compute story: DataHub records where everything came from. Spark pushes its lineage while it
# runs; DataHub's connectors pull the rest (Superset, Trino, the Iceberg catalog).

# %% helper
def beat_datahub(s, d):
    s.say(r"DataHub tracks lineage and metadata|Spark pushes lineage; connectors pull the rest",
          [d.datahub, d.lineage, d.ingest, d.ingest_l, d.spark])
    s.play(Create(d.lineage[0]), FadeIn(d.lineage[1]), Create(d.ingest), FadeIn(d.ingest_l), run_time=1.2)
    s.wait(1.0)


# %% scene ComputeSharing
class ComputeSharing(SpotlightScene):
    """Spark and Trino share one Kueue cohort; a dashboard query reclaims Trino's share by partial preemption."""

    def construct(self):
        self.start()
        d = build_diagram()
        for beat in (beat_layout, beat_data_flow, beat_spark_fills, beat_dashboard_query, beat_partial_preemption,
                     beat_notebook_starts, beat_idle, beat_datahub):
            beat(self, d)
