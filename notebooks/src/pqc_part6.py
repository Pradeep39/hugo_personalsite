# %% [markdown]
# # Part 6. Make the homelab post-quantum ready
# Animations for the private-cloud series, Part 6: why today's public-key cryptography falls to a quantum computer,
# why ML-KEM doesn't, and how the hybrid X25519MLKEM768 key exchange protects traffic today.
# Run the setup cell first, then any scene cell.

# %% helper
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


# %% scene FactoringVsShor
class FactoringVsShor(PacedScene):
    """RSA's hard problem: multiplying primes is easy, factoring the product is hard for a classical computer;
    Shor's algorithm finds the period of a^x mod N instead, and the factors fall out (shown on N = 15, a = 7)."""

    def construct(self):
        title_card(self, r"Today: hard problems from number theory",
                   r"multiplying two primes is easy, recovering them is hard")

        # 1. multiplying is easy
        mul = MathTex("61", r"\times", "53", "=", "3233", font_size=76)
        mul[0].set_color(BLUE); mul[2].set_color(BLUE); mul[4].set_color(YELLOW)
        mul.shift(UP * 2.1)
        easy = Tex(r"easy: instant, even for primes with hundreds of digits", font_size=32, color=GREEN).next_to(mul, DOWN)
        self.play(Write(mul[:3]), run_time=1)
        self.play(Write(mul[3]), FadeIn(mul[4], shift=LEFT * 0.5), run_time=0.8)
        self.play(FadeIn(easy))
        self.wait(0.6)

        # 2. factoring is hard: trial division, one candidate at a time
        rev = MathTex("3233", "=", "?", r"\times", "?", font_size=76)
        rev[0].set_color(YELLOW); rev[2].set_color(BLUE); rev[4].set_color(BLUE)
        rev.shift(DOWN * 0.1)
        hard = Tex(r"hard: test one candidate after another", font_size=32, color=RED).next_to(rev, DOWN)
        self.play(FadeIn(rev, shift=DOWN * 0.3), FadeIn(hard))
        primes = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53]

        def trial(d):
            ok = 3233 % d == 0
            m = MathTex(rf"3233 \div {d}", r"\;\checkmark" if ok else r"\;\times", font_size=44)
            m[1].set_color(GREEN if ok else RED)
            return m.next_to(hard, DOWN, buff=0.45)

        cur = trial(primes[0])
        self.add(cur)
        for d in primes[1:]:
            nxt = trial(d)
            self.play(Transform(cur, nxt), run_time=0.13 if d != 53 else 0.4)
        found = MathTex("3233", "=", "61", r"\times", "53", font_size=76).move_to(rev)
        found[0].set_color(YELLOW); found[2].set_color(BLUE); found[4].set_color(BLUE)
        self.play(TransformMatchingTex(rev, found), run_time=0.8)
        scale = Tex(r"for a 2048-bit RSA key, the best classical methods would need billions of years",
                    font_size=30, color=GREY_A).to_edge(DOWN, buff=0.7)
        self.play(FadeIn(scale))
        self.wait(1.4)
        self.play(*[FadeOut(m) for m in (mul, easy, found, hard, cur, scale)])

        # 3. Shor's idea: turn factoring N = 15 into finding the period of a repeating pattern
        head = Tex(r"Shor's idea: factor $N = 15$ by finding a period", font_size=38).to_edge(UP, buff=0.45)
        sub = Tex(r"pick a number that shares no factor with 15, say 7, and list its powers ", r"mod 15",
                  font_size=29).next_to(head, DOWN, buff=0.22)
        sub[1].set_color(YELLOW)
        self.play(FadeIn(head), FadeIn(sub))

        axes = Axes(x_range=[0, 12, 1], y_range=[0, 15, 5], x_length=6.2, y_length=2.9,
                    axis_config={"color": GREY_B, "include_numbers": False}).move_to([-3.7, -0.55, 0])
        x_lab = MathTex("x", font_size=28, color=GREY_B).next_to(axes.x_axis, RIGHT, buff=0.15)
        f_lab = MathTex(r"7^x \bmod 15", font_size=28, color=YELLOW).next_to(axes.y_axis, UP, buff=0.12).shift(RIGHT * 0.9)
        vals = [pow(7, x, 15) for x in range(12)]
        dots = VGroup(*[Dot(axes.c2p(x, v), color=YELLOW, radius=0.09) for x, v in enumerate(vals)])
        labels = VGroup(*[MathTex(str(v), font_size=24, color=GREY_A).next_to(dots[x], UP, buff=0.1) for x, v in enumerate(vals)])

        # the table: mod 15 = the remainder after dividing by 15
        mod_note = Tex(r"mod 15 = the remainder after dividing by 15", font_size=26, color=YELLOW)
        rows = VGroup(*[MathTex(*t, font_size=32) for t in (
            (r"7^0 = 1", r"\,", r"\;\to\; 1"),
            (r"7^1 = 7", r"\,", r"\;\to\; 7"),
            (r"7^2 = 49", r"= 3 \cdot 15 + 4", r"\;\to\; 4"),
            (r"7^3 = 343", r"= 22 \cdot 15 + 13", r"\;\to\; 13"),
            (r"7^4 = 2401", r"= 160 \cdot 15 + 1", r"\;\to\; 1"),
        )]).arrange(DOWN, buff=0.17, aligned_edge=LEFT)
        for r in rows:
            r[1].set_color(GREY_B); r[2].set_color(YELLOW)
        table = VGroup(mod_note, rows).arrange(DOWN, buff=0.28, aligned_edge=LEFT).move_to([3.2, 0.35, 0])
        self.play(Create(axes), FadeIn(x_lab), FadeIn(f_lab), FadeIn(mod_note))
        for x in range(5):
            self.play(FadeIn(rows[x], shift=LEFT * 0.2), FadeIn(dots[x], scale=0.5), FadeIn(labels[x]), run_time=0.7)
        back = Tex(r"back to 1, so the pattern repeats", font_size=26, color=BLUE).next_to(rows, DOWN, buff=0.25, aligned_edge=LEFT)
        self.play(Indicate(rows[4][2], color=BLUE), FadeIn(back), run_time=0.7)
        self.play(LaggedStart(*[AnimationGroup(FadeIn(d, scale=0.5), FadeIn(l)) for d, l in zip(dots[5:], labels[5:])], lag_ratio=0.15), run_time=0.9)
        braces = VGroup(*[BraceBetweenPoints(axes.c2p(k, -0.6), axes.c2p(k + 4, -0.6), direction=DOWN, color=BLUE) for k in (0, 4, 8)])
        r_lab = MathTex(r"\text{period } r = 4", font_size=34, color=BLUE).next_to(braces, DOWN, buff=0.1)
        self.play(LaggedStart(*[GrowFromCenter(b) for b in braces], lag_ratio=0.25), Write(r_lab), run_time=0.9)
        quantum = VGroup(*[Tex(t, font_size=25, color=BLUE_B) for t in (
            r"Finding $r$ is the only quantum step. For a 2048-bit $N$",
            r"the pattern is far too long to walk through, but the",
            r"quantum Fourier transform reads its period off directly.",
        )]).arrange(DOWN, buff=0.08, aligned_edge=LEFT).next_to(back, DOWN, buff=0.35, aligned_edge=LEFT)
        self.play(FadeIn(quantum), run_time=0.7)
        self.wait(1.8)

        # 4. why the period hands over the factors: a difference of squares and two gcds
        head2 = Tex(r"Why the period gives the factors", font_size=38).move_to(head)
        self.play(*[FadeOut(m) for m in (sub, axes, x_lab, f_lab, dots, labels, braces, r_lab, table, back, quantum)],
                  Transform(head, head2), run_time=0.8)
        steps = VGroup(
            MathTex(r"7^4 \bmod 15 = 1", r"\quad\Rightarrow\quad", r"7^4 - 1 = 2400 = 160 \times 15", font_size=34),
            MathTex(r"7^4 - 1", r"= (7^2 - 1)(7^2 + 1)", r"= 48 \times 50", font_size=34),
            Tex(r"15 divides $48 \times 50$ but neither 48 nor 50, so its factors are split between them", font_size=28),
            Tex(r"gcd = greatest common divisor, quick on any computer (Euclid's algorithm)", font_size=26, color=GREY_A),
            MathTex(r"\gcd(48,\ 15) = 3", r"\qquad", r"\gcd(50,\ 15) = 5", font_size=36),
            MathTex(r"15 = 3 \times 5", font_size=50, color=YELLOW),
        ).arrange(DOWN, buff=0.3).move_to([0, 0.15, 0])
        steps[0][2].set_color(YELLOW)
        steps[1][2].set_color(YELLOW)
        diff = Tex(r"(difference of squares)", font_size=24, color=GREY_A).next_to(steps[1], RIGHT, buff=0.3)
        VGroup(steps[1], diff).set_x(0)        # centre the row together with its note
        self.play(Write(steps[0]), run_time=0.9)
        self.wait(0.4)
        self.play(Write(steps[1]), FadeIn(diff), run_time=0.9)
        self.wait(0.4)
        self.play(FadeIn(steps[2]), run_time=0.6)
        self.wait(0.6)
        self.play(FadeIn(steps[3]), Write(steps[4]), run_time=0.9)
        self.play(Write(steps[5]), run_time=0.6)
        self.wait(0.4)
        verdict = Tex(r"Only the period needed a quantum computer, and Shor's algorithm\\"
                      r"finds it fast for 2048-bit numbers too: RSA falls,\\"
                      r"and elliptic curves (discrete logarithms) fall the same way.",
                      font_size=27, color=RED).move_to([0, -3.05, 0])
        verdict.add_background_rectangle(opacity=0.9, buff=0.12)
        self.play(FadeIn(verdict), run_time=0.7)
        self.wait(2.5)


# %% scene LatticeLWE
class LatticeLWE(PacedScene):
    """ML-KEM's hard problem: a linear system A s = b is easy (elimination); add a little noise e and recovering s
    becomes a closest-lattice-point problem, easy to see in 2D and believed hard in hundreds of dimensions."""

    def construct(self):
        title_card(self, r"ML-KEM: noisy linear algebra", r"Module Learning With Errors (NIST FIPS 203)")

        clean = MathTex(r"A\,\vec s", "=", r"\vec b", font_size=60).shift(UP * 2.3 + LEFT * 3.2)
        clean_note = Tex(r"elimination recovers $\vec s$\\(as in the Systems of Equations post)", font_size=28, color=GREEN).next_to(clean, DOWN)
        noisy = MathTex(r"A\,\vec s", "+", r"\vec e", "=", r"\vec b", font_size=60).shift(UP * 2.3 + RIGHT * 3.0)
        noisy[2].set_color(ORANGE)
        noisy_note = Tex(r"a little noise $\vec e$:\\now it is a lattice problem", font_size=28, color=ORANGE).next_to(noisy, DOWN)
        self.play(Write(clean), FadeIn(clean_note))
        self.wait(0.6)
        self.play(TransformFromCopy(clean, noisy), FadeIn(noisy_note))
        self.wait(0.8)

        # the lattice: every integer combination of two basis vectors
        u, v = np.array([1.15, 0.25]), np.array([0.45, 0.95])
        origin = np.array([-0.6, -1.75])
        pts = []
        for i in range(-9, 10):
            for j in range(-6, 7):
                p = origin + i * u + j * v
                if -6.6 < p[0] < 6.6 and -3.25 < p[1] < 0.15:
                    pts.append(p)
        lattice = VGroup(*[Dot([*p, 0], radius=0.05, color=BLUE_B) for p in pts])
        bu = Arrow([*origin, 0], [*(origin + u), 0], buff=0, color=GREEN, stroke_width=5, max_tip_length_to_length_ratio=0.25)
        bv = Arrow([*origin, 0], [*(origin + v), 0], buff=0, color=RED, stroke_width=5, max_tip_length_to_length_ratio=0.25)
        self.play(FadeIn(lattice, lag_ratio=0.01), GrowArrow(bu), GrowArrow(bv), run_time=1.4)
        lab = Tex(r"lattice: every whole-number mix of two vectors", font_size=28).to_corner(DL, buff=0.3)
        lab.add_background_rectangle(opacity=0.85, buff=0.1)
        self.play(FadeIn(lab))

        hidden = origin + 3 * u + 1 * v
        target = hidden + np.array([0.21, -0.17])                      # a lattice point plus a little noise
        star = Star(n=5, outer_radius=0.16, color=YELLOW, fill_opacity=1).move_to([*target, 0])
        t_lab = MathTex(r"\vec b", font_size=36, color=YELLOW).next_to(star, UR, buff=0.05)
        self.play(FadeIn(star, scale=0.4), Write(t_lab))
        ring = Circle(radius=0.42, color=YELLOW, stroke_width=3).move_to([*target, 0])
        near = Arrow([*target, 0], [*hidden, 0], buff=0.06, color=YELLOW, stroke_width=4, max_tip_length_to_length_ratio=0.35)
        q2d = Tex(r"find the nearest lattice point: easy to see in 2D", font_size=30, color=YELLOW).to_corner(DR, buff=0.3)
        q2d.add_background_rectangle(opacity=0.85, buff=0.1)
        self.play(Create(ring), GrowArrow(near), FadeIn(q2d))
        self.wait(1.2)

        hard = Tex(r"ML-KEM-768: hundreds of dimensions, numbers mod 3329.\\"
                   r"No known fast algorithm, classical or quantum.", font_size=34, color=GREEN)
        hard.add_background_rectangle(opacity=0.92, buff=0.2)
        hard.move_to([0, 0.75, 0])
        self.play(FadeOut(q2d), FadeOut(clean_note), FadeOut(noisy_note), lattice.animate.set_opacity(0.6), FadeIn(hard, shift=UP * 0.2))
        self.wait(3)


# %% scene TLSHandshake
class TLSHandshake(PacedScene):
    """Today's key exchange as a sequence diagram: a TLS 1.3 handshake with X25519. Both sides send public shares,
    compute the same secret S without sending it, the certificate's signature proves the server, and the traffic is
    encrypted with keys derived from S. An eavesdropper records everything that crosses the wire."""

    def construct(self):
        title_card(self, r"How today's key exchange works", r"a TLS 1.3 handshake with X25519 (elliptic-curve Diffie-Hellman)")
        XL, XR, TOP, BOT = -4.3, 4.3, 3.05, -1.75

        def head(name, x, w=2.9):
            b = RoundedRectangle(width=w, height=0.7, corner_radius=0.15, color=GREY_B, fill_color=GREY_E, fill_opacity=1)
            return VGroup(b, Tex(name, font_size=28).move_to(b)).move_to([x, 3.45, 0])

        def life(x):
            return DashedLine([x, TOP, 0], [x, BOT, 0], color=GREY_C, dash_length=0.12)

        def msg(y, left_to_right, label, color=WHITE, both=False):
            a, b = ([XL, y, 0], [XR, y, 0]) if left_to_right else ([XR, y, 0], [XL, y, 0])
            arr = (DoubleArrow(a, b, buff=0.05, color=color, stroke_width=5, tip_length=0.22) if both
                   else Arrow(a, b, buff=0.05, color=color, stroke_width=5, max_tip_length_to_length_ratio=0.03))
            lab = Tex(label, font_size=27, color=color).next_to(arr, UP, buff=0.08)
            return arr, lab

        def note(x_side, y, *lines, color=GREY_A):
            g = VGroup(*[Tex(l, font_size=23, color=color) for l in lines]).arrange(DOWN, buff=0.06)
            return g.move_to([x_side, y, 0])

        browser, server = head("browser", XL), head("server: pradeepr.cloud", XR, 3.6)
        self.play(FadeIn(browser), FadeIn(server), Create(life(XL)), Create(life(XR)))

        # the eavesdropper's record, filled in as messages cross the wire
        rec_box = RoundedRectangle(width=8.6, height=0.95, corner_radius=0.15, color=RED_D).move_to([0, -2.45, 0])
        rec_title = Tex(r"an eavesdropper records:", font_size=24, color=RED_C).move_to([0, -2.17, 0])
        self.play(Create(rec_box), FadeIn(rec_title))
        rec = VGroup()

        def record(tex):
            item = MathTex(tex, font_size=30, color=RED_B)
            if len(rec):
                item.next_to(rec[-1], RIGHT, buff=0.45)
            else:
                item.move_to([-3.6, -2.62, 0])
            rec.add(item)
            return item

        # 1. ClientHello with the browser's public share
        na = note(-6.05, 2.5, r"picks secret $a$", r"$A = a \cdot G$")
        self.play(FadeIn(na))
        arr, lab = msg(2.3, True, r"ClientHello: key share $A$", BLUE)
        self.play(GrowArrow(arr), FadeIn(lab))
        self.play(FadeIn(record("A"), shift=DOWN * 0.3))

        # 2. ServerHello with the server's public share
        nb = note(6.05, 1.7, r"picks secret $b$", r"$B = b \cdot G$")
        self.play(FadeIn(nb))
        arr, lab = msg(1.45, False, r"ServerHello: key share $B$", BLUE)
        self.play(GrowArrow(arr), FadeIn(lab))
        self.play(FadeIn(record("B"), shift=DOWN * 0.3))

        # 3. both sides compute the same secret, which is never sent
        sa = MathTex(r"S = a \cdot B", font_size=34, color=YELLOW).move_to([-6.05, 0.65, 0])
        sb = MathTex(r"S = b \cdot A", font_size=34, color=YELLOW).move_to([6.05, 0.65, 0])
        same = Tex(r"both get the same $S = ab \cdot G$: it never crosses the network", font_size=27, color=YELLOW).move_to([0, 0.65, 0])
        self.play(Write(sa), Write(sb))
        self.play(FadeIn(same))
        self.wait(0.8)

        # 4. the certificate proves who answered: the server signs the handshake
        arr, lab = msg(-0.4, False, r"certificate + signature over the handshake", GREEN)
        self.play(GrowArrow(arr), FadeIn(lab))
        nc = note(-6.05, -0.4, r"checks it with", r"Let's Encrypt", r"(Part 3)", color=GREEN)
        self.play(FadeIn(nc), FadeIn(record(r"\text{certificate}"), shift=DOWN * 0.3))

        # 5. the traffic, encrypted with session keys derived from S
        arr, lab = msg(-1.3, True, r"application data, encrypted with session keys from $S$ (AES-GCM)", YELLOW, both=True)
        self.play(GrowFromCenter(arr), FadeIn(lab))
        self.play(FadeIn(record(r"\text{ciphertext}"), shift=DOWN * 0.3))
        self.wait(1)

        # the catch, "harvest now, decrypt later": the record is kept, and Shor's algorithm opens it later.
        # Dim the diagram and put the explanation mid-screen, clear of the video player's controls when paused.
        keep = {rec_box, rec_title, *rec}
        self.play(*[m.animate.set_opacity(0.22) for m in self.mobjects if m not in keep], run_time=0.8)
        harvest = Tex(r"harvest now: everything that crossed the wire is kept", font_size=24, color=RED_C).move_to(rec_title)
        self.play(Transform(rec_title, harvest))
        hn = Tex(r"``Harvest now, decrypt later''", font_size=42, color=RED)
        steps = VGroup(
            Tex(r"\textbf{Harvest now:} record $A$, $B$ and the ciphertext today.", font_size=29),
            Tex(r"\textbf{Decrypt later:} Shor's algorithm recovers the secret $a$ from $A = a \cdot G$.", font_size=29),
            Tex(r"($G$ is a public constant; this is the elliptic-curve discrete logarithm.)", font_size=24, color=GREY_A),
            Tex(r"Then $S = a \cdot B$ gives the session keys, and the whole recording decrypts.", font_size=29),
        ).arrange(DOWN, aligned_edge=LEFT, buff=0.22)
        panel = VGroup(hn, steps).arrange(DOWN, buff=0.4).move_to([0, 0.75, 0])
        bg = BackgroundRectangle(panel, fill_opacity=0.94, buff=0.3)
        frame = SurroundingRectangle(panel, color=RED_D, buff=0.3, corner_radius=0.15)
        self.play(FadeIn(bg), Create(frame), FadeIn(hn, shift=DOWN * 0.2))
        self.play(FadeIn(steps[0]), *[Indicate(rec[i], color=RED, scale_factor=1.3) for i in (0, 1, 3)])
        self.wait(1)
        self.play(FadeIn(steps[1]), FadeIn(steps[2]), Indicate(rec[0], color=RED, scale_factor=1.5))
        self.wait(1.2)
        self.play(FadeIn(steps[3]), Indicate(rec[1], color=RED, scale_factor=1.3), Indicate(rec[3], color=RED, scale_factor=1.3))
        self.wait(4)



# %% scene HybridKeyExchange
class HybridKeyExchange(PacedScene):
    """X25519MLKEM768: one TLS handshake runs both key exchanges and feeds both secrets into one session key, so an
    attacker has to break both. A quantum computer breaks X25519; ML-KEM holds, and so does the key."""

    def construct(self):
        title_card(self, r"Hybrid key exchange: X25519MLKEM768", r"two key exchanges, one session key")

        def party(name, x):
            b = RoundedRectangle(width=2.3, height=3.4, corner_radius=0.2, color=GREY_B, fill_color=GREY_E, fill_opacity=1)
            t = Tex(name, font_size=32).next_to(b, UP, buff=0.15)
            return VGroup(b, t).move_to([x, 0.2, 0])

        browser, envoy = party("browser", -5.6), party("Envoy Gateway", 0.4)
        self.play(FadeIn(browser), FadeIn(envoy))

        lanes = {}
        for key, y, label, col in (("x", 1.0, r"X25519 (elliptic curve)", BLUE), ("m", -0.6, r"ML-KEM-768 (lattice)", GREEN)):
            arr = DoubleArrow([-4.4, y, 0], [-0.8, y, 0], buff=0, color=col, stroke_width=5, tip_length=0.22)
            lab = Tex(label, font_size=28, color=col).next_to(arr, UP, buff=0.1)
            lanes[key] = VGroup(arr, lab)
        self.play(GrowFromCenter(lanes["x"][0]), FadeIn(lanes["x"][1]))
        self.play(GrowFromCenter(lanes["m"][0]), FadeIn(lanes["m"][1]))

        k1 = MathTex("k_1", font_size=44, color=BLUE).move_to([2.25, 1.0, 0])
        k2 = MathTex("k_2", font_size=44, color=GREEN).move_to([2.25, -0.6, 0])
        self.play(FadeIn(k1, shift=RIGHT * 0.3), FadeIn(k2, shift=RIGHT * 0.3))
        kdf = RoundedRectangle(width=1.4, height=1.0, corner_radius=0.15, color=WHITE).move_to([4.1, 0.2, 0])
        kdf_t = Tex("KDF", font_size=30).move_to(kdf)
        a1 = Arrow(k1.get_right(), kdf.get_left() + UP * 0.25, buff=0.12, color=BLUE, stroke_width=4)
        a2 = Arrow(k2.get_right(), kdf.get_left() + DOWN * 0.25, buff=0.12, color=GREEN, stroke_width=4)
        key = RoundedRectangle(width=1.7, height=0.8, corner_radius=0.15, color=YELLOW, fill_color=YELLOW, fill_opacity=0.25).move_to([6.1, 0.2, 0])
        key_t = Tex("session key", font_size=26, color=YELLOW).move_to(key)
        a3 = Arrow(kdf.get_right(), key.get_left(), buff=0.08, color=YELLOW, stroke_width=4)
        self.play(GrowArrow(a1), GrowArrow(a2), Create(kdf), Write(kdf_t))
        self.play(GrowArrow(a3), FadeIn(key), Write(key_t))
        both = Tex(r"to read the traffic, an attacker must break both", font_size=32).to_edge(DOWN, buff=1.0)
        self.play(FadeIn(both))
        self.wait(1.2)

        attacker = Tex(r"quantum computer + Shor's algorithm", font_size=30, color=RED).move_to([-2.6, 2.6, 0])
        self.play(FadeIn(attacker, shift=DOWN * 0.2))
        cross = Cross(lanes["x"][0], stroke_color=RED, stroke_width=8, scale_factor=0.6)
        self.play(Create(cross), lanes["x"].animate.set_opacity(0.35), k1.animate.set_opacity(0.35))
        holds = SurroundingRectangle(lanes["m"], color=GREEN, buff=0.1)
        hold_t = Tex(r"ML-KEM holds", font_size=30, color=GREEN).next_to(holds, DOWN, buff=0.12)
        self.play(Create(holds), FadeIn(hold_t), Indicate(k2, color=GREEN, scale_factor=1.3), Indicate(key, color=YELLOW, scale_factor=1.12))
        safe = Tex(r"the session key stays secret, and recorded traffic stays private", font_size=32, color=YELLOW).move_to(both)
        self.play(Transform(both, safe))
        self.wait(3)
