#!/usr/bin/env python3
"""World's Worst Guard Dog: The Snack Heist — v1 (probe).

A program that paints ONE original wordless comedic image (1024x1024 PNG)
to /output/entry.png: an overly friendly, utterly clueless golden retriever
standing on its hind legs, front paws on the kitchen counter, beaming with
dopey pride while it holds the snack bag open for a tiny masked raccoon
that is stuffing its cheeks on the counter — the heist going cheerfully
wrong, mid-raid, at first glance.

Pure Python standard library only (the grader runs `python3 -P -s` in a
pinned image with no third-party packages): a small 2x-supersampled
rasterizer, painter's-algorithm shapes, and a hand-rolled PNG encoder.
No text, no lettering, no captions anywhere in the picture.
No network, no files read: everything is drawn from constants below.
"""
import math
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SS = 2                      # supersampling factor
W, H = 1024, 1024           # final image size
SW, SH = W * SS, H * SS     # raster size


def rgb(hexs):
    """'#rrggbb' -> (r, g, b)."""
    h = hexs.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def shade(c, f):
    """Scale a colour by f (f < 1 darkens, f > 1 lightens, clamped)."""
    return tuple(max(0, min(255, int(v * f))) for v in c)


def mix(a, b, t):
    """Linear blend of two colours, t in [0, 1]."""
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.rows = [bytearray(SW * 3) for _ in range(SH)]

    # -- low level -----------------------------------------------------
    def _span(self, y, x0, x1, c):
        if y < 0 or y >= SH:
            return
        x0 = max(0, x0)
        x1 = min(SW, x1)
        if x1 <= x0:
            return
        row = self.rows[y]
        row[x0 * 3:x1 * 3] = bytes(c) * (x1 - x0)

    def rect(self, x, y, w, h, c):
        x, y, w, h = (int(v * SS) for v in (x, y, w, h))
        for yy in range(y, y + h):
            self._span(yy, x, x + w, c)

    def vgrad(self, x, y, w, y0, y1, c_top, c_bot):
        """Vertical gradient rectangle (coords in 1024 space)."""
        x, y, w = int(x * SS), int(y * SS), int(w * SS)
        y0, y1 = int(y0 * SS), int(y1 * SS)
        for yy in range(y, y + int((y1 - y0))):
            t = (yy - y0) / max(1, (y1 - y0 - 1))
            self._span(yy, x, x + w, mix(c_top, c_bot, t))

    def ellipse(self, cx, cy, rx, ry, c):
        cx, cy, rx, ry = (int(v * SS) for v in (cx, cy, rx, ry))
        for yy in range(cy - ry, cy + ry + 1):
            dy = (yy - cy) / float(ry)
            if abs(dy) > 1:
                continue
            dx = int(rx * math.sqrt(max(0.0, 1.0 - dy * dy)))
            self._span(yy, cx - dx, cx + dx + 1, c)

    def circle(self, cx, cy, r, c):
        self.ellipse(cx, cy, r, r, c)

    def poly(self, pts, c):
        """Scanline-filled polygon; pts in 1024 space."""
        pts = [(int(x * SS), int(y * SS)) for x, y in pts]
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for yy in range(max(0, min(ys)), min(SH, max(ys) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    t = (yy - y1) / float(y2 - y1)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i]), int(xs[i + 1]) + 1, c)

    def thick_line(self, x1, y1, x2, y2, w, c):
        """Round-capped thick line via circles along the segment."""
        steps = int(max(abs(x2 - x1), abs(y2 - y1)) * SS / max(1, w * SS / 3)) + 2
        for i in range(steps + 1):
            t = i / float(steps)
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2.0, c)

    def arc(self, cx, cy, r, a0, a1, w, c):
        """Arc stroke, angles in degrees, 0 = east, positive clockwise
        (screen y grows downwards)."""
        steps = max(8, int(abs(a1 - a0) / 3))
        prev = None
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            p = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev is not None:
                self.thick_line(prev[0], prev[1], p[0], p[1], w, c)
            prev = p

    def ring(self, cx, cy, r, w, c):
        self.arc(cx, cy, r, 0, 360, w, c)

    def speckle(self, x, y, w, h, colors, n, seed=7, rmax=3):
        """Deterministic speckles (crumbs / texture) inside a rect."""
        import random
        rnd = random.Random(seed)
        for _ in range(n):
            px = x + rnd.random() * w
            py = y + rnd.random() * h
            self.circle(px, py, rnd.uniform(0.8, rmax), rnd.choice(colors))

    # -- output --------------------------------------------------------
    def downsample_png(self):
        """2x2 box downsample to 1024x1024, then PNG-encode (zlib, level 9,
        per-row best of None/Sub/Up filters). Returns PNG bytes."""
        out = bytearray(W * H * 3)
        for y in range(H):
            r0 = self.rows[2 * y]
            r1 = self.rows[2 * y + 1]
            o = y * W * 3
            for x in range(W):
                i0 = (2 * x) * 3
                for k in range(3):
                    out[o + x * 3 + k] = (
                        r0[i0 + k] + r0[i0 + 3 + k]
                        + r1[i0 + k] + r1[i0 + 3 + k]) >> 2
        raw = bytearray()
        prev = bytes(W * 3)
        for y in range(H):
            row = bytes(out[y * W * 3:(y + 1) * W * 3])
            cand = [(0, row)]
            sub = bytearray(W * 3)
            for i in range(W * 3):
                left = row[i - 3] if i >= 3 else 0
                sub[i] = (row[i] - left) & 0xFF
            cand.append((1, bytes(sub)))
            up = bytearray(W * 3)
            for i in range(W * 3):
                up[i] = (row[i] - prev[i]) & 0xFF
            cand.append((2, bytes(up)))
            best = min(cand, key=lambda t: sum(
                (b if b < 128 else 256 - b) for b in t[1][::7]))
            raw.append(best[0])
            raw.extend(best[1])
            prev = row
        comp = zlib.compress(bytes(raw), 9)

        def chunk(typ, data):
            c = struct.pack(">I", len(data)) + typ + data
            return c + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)

        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
        png += chunk(b"IDAT", comp)
        png += chunk(b"IEND", b"")
        return bytes(png)

# ----------------------------------------------------------------------
# Palette
# ----------------------------------------------------------------------
WALL_TOP = rgb("#f7e8c8")
WALL_BOT = rgb("#eecfa0")
FLOOR = rgb("#b98a5a")
FLOOR_DARK = rgb("#9d7247")
COUNTER_TOP = rgb("#e8b06a")
COUNTER_FACE = rgb("#c98d4e")
COUNTER_SHADOW = rgb("#a96f38")
SKY_TOP = rgb("#8ec8ee")
SKY_BOT = rgb("#dff2fb")
GOLD = rgb("#e8a94e")          # dog golden fur
GOLD_DARK = rgb("#c98a35")
GOLD_LIGHT = rgb("#f6cf8a")
CREAM = rgb("#fbeed2")
BROWN_DARK = rgb("#5a3a1e")
BLACK = rgb("#241a12")
NOSE = rgb("#1c1410")
TONGUE = rgb("#f08bb0")
TONGUE_DARK = rgb("#d96a92")
RAC_GREY = rgb("#8a8f96")
RAC_DARK = rgb("#5d6167")
RAC_LIGHT = rgb("#d9dde2")
MASK = rgb("#2b2b30")
WHITE = rgb("#ffffff")
JAR = rgb("#cfe8f2")
COOKIE = rgb("#a06a35")
COOKIE_DARK = rgb("#7a4e24")
CHIP_RED = rgb("#d9382b")
POPCORN = rgb("#fff3c4")
MILK = rgb("#f4f8fb")

C = Canvas()


def draw_background():
    # Wall + warm light gradient.
    C.vgrad(0, 0, W, 0, 660, WALL_TOP, WALL_BOT)
    # Soft sun glow, upper right.
    for i in range(26):
        C.circle(830, 130, 250 - i * 8, mix(rgb("#fff6d8"), WALL_TOP, i / 26.0))
    # Floor.
    C.vgrad(0, 830, W, 830, H, FLOOR, FLOOR_DARK)
    for y in (872, 918, 966):
        C.thick_line(0, y, W, y, 3, shade(FLOOR, 0.82))
    C.thick_line(300, 830, 280, H, 3, shade(FLOOR, 0.85))
    C.thick_line(720, 830, 760, H, 3, shade(FLOOR, 0.85))
    # Baseboard.
    C.rect(0, 812, W, 20, rgb("#f3e2bd"))
    C.thick_line(0, 812, W, 812, 3, shade(WALL_BOT, 0.85))

    # Window, top right: sky, sun, clouds, sill, curtains.
    C.rect(636, 46, 340, 372, rgb("#7a5a34"))
    C.vgrad(650, 60, 312, 60, 404, SKY_TOP, SKY_BOT)
    C.circle(880, 130, 42, rgb("#ffd94d"))
    C.circle(880, 130, 30, rgb("#ffe98a"))
    C.ellipse(710, 150, 52, 20, WHITE)
    C.ellipse(750, 142, 40, 17, WHITE)
    C.ellipse(880, 300, 56, 20, WHITE)
    C.ellipse(920, 292, 42, 17, WHITE)
    # Green bushes at the window bottom + a tiny tree outside.
    C.thick_line(700, 404, 700, 330, 12, rgb("#7a5230"))
    C.circle(700, 310, 46, rgb("#4da34d"))
    C.circle(668, 330, 30, rgb("#5cb85c"))
    C.circle(732, 330, 30, rgb("#5cb85c"))
    C.circle(676, 392, 26, rgb("#5cb85c"))
    C.circle(940, 392, 26, rgb("#5cb85c"))
    # Window crossbars + sill.
    C.rect(800, 60, 12, 344, rgb("#7a5a34"))
    C.rect(650, 222, 312, 12, rgb("#7a5a34"))
    C.rect(626, 404, 360, 18, rgb("#8a6a42"))
    # Curtains.
    C.poly([(636, 46), (700, 46), (688, 420), (636, 420)], rgb("#e86a6a"))
    C.poly([(976, 46), (912, 46), (924, 420), (976, 420)], rgb("#e86a6a"))
    C.thick_line(668, 60, 662, 410, 6, shade(rgb("#e86a6a"), 0.8))
    C.thick_line(944, 60, 950, 410, 6, shade(rgb("#e86a6a"), 0.8))

    # Pendant lamp, top left, warm glow.
    C.thick_line(180, 0, 180, 96, 5, BROWN_DARK)
    for i in range(10):
        C.circle(180, 150, 120 - i * 9, mix(rgb("#ffe9a8"), WALL_TOP, i / 10.0))
    C.poly([(150, 96), (210, 96), (228, 150), (132, 150)], rgb("#3f7d5a"))
    C.ellipse(180, 150, 48, 12, rgb("#2e5d42"))
    C.circle(180, 158, 26, rgb("#ffe9a8"))
    C.circle(180, 158, 16, rgb("#fff6d0"))

    # Wall shelf with jars + a potted plant (fills the bare left wall).
    C.rect(48, 296, 272, 12, rgb("#8a6a42"))
    C.rect(48, 308, 272, 5, shade(rgb("#8a6a42"), 0.8))
    for cx, cy, r, fill in ((92, 264, 24, rgb("#e8862e")),
                            (152, 258, 27, rgb("#7cc46a")),
                            (212, 266, 22, rgb("#d9382b"))):
        C.ellipse(cx, cy, r, r + 8, rgb("#d9eef5"))
        C.ellipse(cx, cy + 6, r - 5, r, fill)
        C.rect(cx - r + 2, cy - r - 12, 2 * r - 4, 10, rgb("#8a6a42"))
    C.poly([(268, 296), (292, 296), (288, 268), (272, 268)], rgb("#b3562e"))
    C.circle(280, 252, 22, rgb("#4da34d"))
    C.circle(266, 260, 14, rgb("#5cb85c"))
    C.circle(294, 260, 14, rgb("#5cb85c"))

    # Lower shelf: stacked bowls + teapot (fills wall left of the dog).
    C.rect(44, 470, 170, 12, rgb("#8a6a42"))
    C.rect(44, 482, 170, 5, shade(rgb("#8a6a42"), 0.8))
    C.ellipse(92, 452, 34, 12, rgb("#3f7d5a"))
    C.ellipse(92, 442, 34, 10, rgb("#2e5d42"))
    C.ellipse(92, 434, 28, 9, rgb("#e8b06a"))
    C.ellipse(92, 426, 22, 8, rgb("#d9382b"))
    C.ellipse(168, 448, 24, 20, rgb("#3f7d5a"))
    C.poly([(188, 438), (206, 432), (200, 452)], rgb("#2e5d42"))
    C.arc(146, 448, 12, 90, 270, 6, rgb("#2e5d42"))
    C.circle(168, 426, 6, rgb("#2e5d42"))

    # Striped dish towel on a hook (fills wall right of the clock).
    C.circle(560, 296, 7, BROWN_DARK)
    C.poly([(536, 300), (584, 300), (580, 396), (540, 396)], rgb("#f3e2bd"))
    C.poly([(536, 300), (584, 300), (583, 322), (537, 322)], rgb("#e86a6a"))
    C.poly([(539, 360), (581, 360), (580, 382), (540, 382)], rgb("#e86a6a"))

    # Wall clock (dots only, no numbers) + framed bone picture.
    C.circle(520, 118, 44, WHITE)
    C.ring(520, 118, 44, 6, BROWN_DARK)
    for a in range(0, 360, 30):
        r = math.radians(a)
        C.circle(520 + 34 * math.cos(r), 118 + 34 * math.sin(r), 3, BROWN_DARK)
    C.thick_line(520, 118, 520, 92, 5, BROWN_DARK)
    C.thick_line(520, 118, 540, 126, 5, BROWN_DARK)
    C.circle(520, 118, 5, BROWN_DARK)
    C.rect(64, 170, 110, 84, rgb("#7a5a34"))
    C.rect(72, 178, 94, 68, rgb("#f3e2bd"))
    C.ellipse(119, 212, 26, 10, rgb("#d9b48a"))
    C.circle(98, 204, 8, rgb("#d9b48a"))
    C.circle(98, 220, 8, rgb("#d9b48a"))
    C.circle(140, 204, 8, rgb("#d9b48a"))
    C.circle(140, 220, 8, rgb("#d9b48a"))


def draw_counter():
    # Counter top + face + shadow, spanning the frame.
    C.rect(0, 600, W, 26, COUNTER_TOP)
    C.thick_line(0, 600, W, 600, 4, rgb("#f6cf8a"))
    C.rect(0, 626, W, 190, COUNTER_FACE)
    C.vgrad(0, 626, W, 626, 816, COUNTER_FACE, COUNTER_SHADOW)
    for x in (180, 420, 660, 900):
        C.thick_line(x, 626, x, 816, 3, shade(COUNTER_FACE, 0.8))
    C.rect(0, 626, W, 8, shade(COUNTER_FACE, 0.75))
    # Cabinet knobs.
    for x in (90, 300, 540, 780, 960):
        C.circle(x, 720, 10, rgb("#5a3a1e"))
        C.circle(x - 3, 717, 3, rgb("#d9b48a"))

# ----------------------------------------------------------------------
# The dog: a golden retriever, dopey-proud, leaning on the counter.
# ----------------------------------------------------------------------
def draw_dog():
    # Wagging tail first (behind body): three pale ghost tails + the tail.
    for ang, col in ((-38, mix(GOLD, WHITE, 0.45)),
                     (-18, mix(GOLD, WHITE, 0.30)),
                     (2, mix(GOLD, WHITE, 0.15))):
        r = math.radians(ang)
        tx = 480 + 120 * math.cos(r)
        ty = 800 + 120 * math.sin(r)
        C.thick_line(470, 800, tx, ty, 34, col)
        C.circle(tx, ty, 30, col)
    C.thick_line(470, 800, 610, 700, 36, GOLD)
    C.circle(610, 700, 34, GOLD)
    C.circle(610, 700, 20, GOLD_LIGHT)
    # Motion arcs around the tail tip.
    C.arc(610, 700, 62, -110, -30, 6, mix(GOLD, WHITE, 0.5))
    C.arc(610, 700, 84, -100, -40, 5, mix(GOLD, WHITE, 0.6))

    # Body + chest + belly.
    C.ellipse(330, 800, 152, 178, GOLD)
    C.ellipse(330, 800, 152, 178, GOLD)  # solid fill pass
    C.ellipse(330, 810, 104, 138, GOLD_LIGHT)
    C.ellipse(330, 860, 78, 92, CREAM)
    # Hind feet on the floor.
    C.ellipse(248, 962, 62, 30, GOLD_DARK)
    C.ellipse(412, 962, 62, 30, GOLD_DARK)
    C.ellipse(248, 952, 52, 22, GOLD)
    C.ellipse(412, 952, 52, 22, GOLD)
    for dx in (-24, 0, 24):
        C.thick_line(248 + dx, 940, 248 + dx, 968, 4, GOLD_DARK)
        C.thick_line(412 + dx, 940, 412 + dx, 968, 4, GOLD_DARK)

    # Floppy ears (behind the head).
    C.ellipse(196, 500, 42, 92, GOLD_DARK)
    C.ellipse(464, 500, 42, 92, GOLD_DARK)
    C.ellipse(200, 505, 26, 70, shade(GOLD_DARK, 0.85))
    C.ellipse(460, 505, 26, 70, shade(GOLD_DARK, 0.85))

    # Head.
    C.ellipse(330, 462, 152, 136, GOLD)
    C.ellipse(330, 500, 118, 96, GOLD_LIGHT)  # cheek / face patch
    # Forehead tuft.
    C.poly([(300, 336), (330, 312), (360, 336), (348, 356), (330, 344),
            (312, 356)], GOLD_LIGHT)

    # Tiny tilted security cap.
    C.poly([(258, 352), (330, 318), (402, 352), (392, 366), (268, 366)],
           rgb("#2e4a7a"))
    C.ellipse(330, 350, 74, 16, rgb("#24406e"))
    C.poly([(396, 352), (430, 362), (398, 372)], rgb("#24406e"))
    C.circle(330, 318, 10, rgb("#ffd94d"))

    # Happy squeezed-shut eyes (upside-down U arcs) + raised brows.
    C.arc(262, 452, 34, 180, 360, 12, BROWN_DARK)
    C.arc(398, 452, 34, 180, 360, 12, BROWN_DARK)
    C.arc(262, 414, 30, 200, 340, 8, shade(GOLD_DARK, 0.8))
    C.arc(398, 414, 30, 200, 340, 8, shade(GOLD_DARK, 0.8))
    # Blush.
    C.ellipse(218, 520, 26, 16, rgb("#f2a594"))
    C.ellipse(442, 520, 26, 16, rgb("#f2a594"))

    # Muzzle, nose, huge open grin, lolling tongue.
    C.ellipse(330, 522, 88, 58, CREAM)
    C.ellipse(330, 556, 74, 46, rgb("#7a2e22"))       # open mouth
    C.ellipse(330, 540, 74, 30, rgb("#5e2218"))
    # Tongue, hanging out to one side.
    C.ellipse(352, 580, 40, 46, TONGUE)
    C.ellipse(352, 580, 40, 46, TONGUE)
    C.thick_line(352, 552, 352, 606, 5, TONGUE_DARK)
    C.ellipse(340, 566, 12, 8, rgb("#f9b8cc"))
    # Nose + shine + smile lines.
    C.poly([(296, 470), (364, 470), (348, 500), (312, 500)], NOSE)
    C.ellipse(330, 484, 34, 12, NOSE)
    C.ellipse(316, 476, 10, 6, WHITE)
    C.arc(330, 522, 46, 20, 160, 6, BROWN_DARK)
    # Drool drop falling from the tongue.
    C.ellipse(398, 640, 9, 13, rgb("#bfe3f2"))
    C.circle(398, 634, 5, WHITE)

    # Red bandana around the neck.
    C.poly([(252, 612), (330, 648), (408, 612), (408, 640), (330, 676),
            (252, 640)], rgb("#d9382b"))
    C.poly([(330, 648), (306, 690), (354, 690)], rgb("#b32a20"))
    C.circle(330, 652, 12, rgb("#ffd94d"))

    # Front legs reaching up onto the counter, paws flat on top.
    C.thick_line(252, 640, 236, 606, 46, GOLD)
    C.thick_line(408, 640, 424, 606, 46, GOLD)
    C.ellipse(236, 606, 46, 20, GOLD)
    C.ellipse(424, 606, 46, 20, GOLD)
    C.ellipse(236, 600, 40, 14, GOLD_LIGHT)
    C.ellipse(424, 600, 40, 14, GOLD_LIGHT)
    for dx in (-18, 0, 18):
        C.thick_line(236 + dx, 592, 236 + dx, 612, 4, GOLD_DARK)
        C.thick_line(424 + dx, 592, 424 + dx, 612, 4, GOLD_DARK)

# ----------------------------------------------------------------------
# The raccoon: tiny, masked, cheeks stuffed, mid-heist on the counter.
# ----------------------------------------------------------------------
def draw_raccoon():
    # Striped tail curling up behind the body.
    tail_pts = [(852, 592), (886, 560), (912, 520), (922, 478), (912, 442)]
    for i in range(len(tail_pts) - 1):
        x1, y1 = tail_pts[i]
        x2, y2 = tail_pts[i + 1]
        C.thick_line(x1, y1, x2, y2, 30, RAC_GREY)
    for i, (x, y) in enumerate(tail_pts):
        if i in (1, 3):
            C.circle(x, y, 11, RAC_DARK)
    C.circle(912, 442, 12, RAC_DARK)

    # Feet planted on the counter.
    C.ellipse(748, 598, 30, 14, RAC_DARK)
    C.ellipse(830, 598, 30, 14, RAC_DARK)

    # Body + belly.
    C.ellipse(790, 540, 70, 72, RAC_GREY)
    C.ellipse(790, 552, 46, 52, RAC_LIGHT)

    # Ears.
    C.poly([(742, 412), (762, 384), (778, 412)], RAC_DARK)
    C.poly([(802, 412), (818, 384), (838, 412)], RAC_DARK)
    C.poly([(750, 408), (762, 392), (772, 408)], rgb("#f2a594"))
    C.poly([(808, 408), (818, 392), (830, 408)], rgb("#f2a594"))

    # Head.
    C.circle(790, 452, 62, RAC_GREY)
    C.ellipse(790, 470, 52, 40, RAC_LIGHT)
    # Burglar mask band.
    C.ellipse(790, 446, 60, 24, MASK)
    C.poly([(730, 446), (850, 446), (850, 452), (730, 452)], MASK)
    # Wide pleased eyes + raised white brows.
    C.circle(762, 446, 17, WHITE)
    C.circle(818, 446, 17, WHITE)
    C.circle(764, 448, 8, BLACK)
    C.circle(816, 448, 8, BLACK)
    C.circle(761, 445, 3, WHITE)
    C.circle(813, 445, 3, WHITE)
    C.arc(762, 420, 20, 200, 340, 6, WHITE)
    C.arc(818, 420, 20, 200, 340, 6, WHITE)

    # Stuffed cheeks bulging with cookies + crumbs.
    C.circle(750, 496, 26, RAC_LIGHT)
    C.circle(830, 496, 26, RAC_LIGHT)
    C.circle(742, 490, 4, COOKIE_DARK)
    C.circle(758, 502, 3, COOKIE_DARK)
    C.circle(836, 492, 4, COOKIE_DARK)
    C.circle(824, 504, 3, COOKIE_DARK)
    # Nose + huge toothy grin.
    C.ellipse(790, 478, 12, 8, NOSE)
    C.arc(790, 486, 30, 15, 165, 6, BROWN_DARK)
    C.rect(776, 500, 28, 10, WHITE)
    C.thick_line(790, 500, 790, 510, 3, BROWN_DARK)

    # One paw holds a cookie to its mouth; the other steadies the jar.
    C.thick_line(742, 540, 716, 506, 20, RAC_GREY)
    C.circle(716, 506, 13, RAC_GREY)
    C.circle(838, 512, 26, COOKIE)          # cookie at its cheek
    C.circle(838, 512, 26, COOKIE)
    C.circle(830, 504, 4, COOKIE_DARK)
    C.circle(846, 518, 4, COOKIE_DARK)
    C.circle(840, 506, 3, rgb("#3a2410"))
    C.thick_line(838, 548, 856, 530, 20, RAC_GREY)
    C.circle(856, 530, 13, RAC_GREY)


# ----------------------------------------------------------------------
# Snacks: the raid in progress on the counter, and the floor below.
# ----------------------------------------------------------------------
def cookie(cx, cy, r):
    C.circle(cx, cy, r, COOKIE)
    C.circle(cx, cy, int(r * 0.75), shade(COOKIE, 1.12))
    for dx, dy in ((-0.4, -0.3), (0.35, -0.35), (0.0, 0.3), (-0.3, 0.4),
                   (0.4, 0.25)):
        C.circle(cx + dx * r, cy + dy * r, max(2, int(r * 0.14)),
                 rgb("#3a2410"))


def draw_snacks():
    # Tipped cookie jar, lid off, cookies spilling toward the dog.
    C.poly([(452, 566), (512, 554), (528, 600), (468, 608)], JAR)
    C.ellipse(490, 582, 34, 26, shade(JAR, 0.9))
    cookie(484, 574, 16)
    cookie(500, 592, 14)
    C.ellipse(448, 556, 26, 10, rgb("#8a6a42"))   # jar lid, off to the side
    C.ellipse(448, 552, 26, 7, rgb("#a8814f"))
    cookie(640, 612, 16)
    cookie(700, 614, 14)
    cookie(560, 614, 15)
    cookie(500, 612, 13)
    cookie(950, 612, 14)

    # Open chip bag, chips sticking out, held open by the dog's pride.
    C.poly([(548, 600), (592, 600), (606, 548), (560, 540), (534, 556)],
           CHIP_RED)
    C.poly([(548, 600), (592, 600), (600, 570), (542, 570)], shade(CHIP_RED, 0.8))
    C.poly([(552, 548), (566, 522), (580, 546)], rgb("#ffd94d"))
    C.poly([(572, 550), (588, 524), (598, 548)], rgb("#ffe98a"))
    C.poly([(560, 546), (570, 528), (582, 546)], rgb("#f2b93c"))

    # Popcorn bowl, overflowing.
    C.ellipse(668, 586, 40, 26, rgb("#3f7d5a"))
    C.ellipse(668, 580, 40, 14, rgb("#2e5d42"))
    for dx, dy, r in ((-24, -14, 11), (-8, -20, 12), (10, -18, 11),
                      (26, -12, 10), (0, -8, 10), (-16, -6, 9), (18, -6, 9)):
        C.circle(668 + dx, 580 + dy, r, POPCORN)
        C.circle(668 + dx - 3, 580 + dy - 3, 3, rgb("#e8c86a"))
    C.ellipse(668, 600, 34, 10, shade(rgb("#3f7d5a"), 0.8))

    # Tipped milk carton + puddle.
    C.poly([(946, 600), (978, 592), (992, 566), (962, 558), (940, 574)],
           MILK)
    C.poly([(962, 558), (978, 552), (992, 566), (978, 572)], rgb("#d7e6ef"))
    C.ellipse(960, 606, 34, 8, rgb("#eef6fb"))
    C.ellipse(986, 610, 18, 6, rgb("#eef6fb"))

    # Banana bunch, half-peeled, beside the jar.
    C.thick_line(920, 600, 906, 566, 14, rgb("#ffd94d"))
    C.thick_line(936, 602, 928, 562, 14, rgb("#f2c230"))
    C.thick_line(950, 600, 946, 566, 14, rgb("#ffd94d"))
    C.circle(928, 562, 8, rgb("#7a5230"))

    # Crumbs everywhere on the counter.
    C.speckle(180, 604, 760, 16, [COOKIE_DARK, COOKIE, rgb("#e8c86a")],
              46, seed=11, rmax=3)
    C.speckle(60, 830, 900, 150, [COOKIE_DARK, COOKIE, rgb("#e8c86a")],
              40, seed=23, rmax=3)

    # Floor: overturned dog bowl, bone, and the guard's abandoned whistle.
    C.ellipse(120, 948, 52, 18, rgb("#3f7d5a"))
    C.ellipse(120, 942, 52, 12, rgb("#2e5d42"))
    C.ellipse(120, 938, 40, 8, rgb("#1d3d2c"))
    C.ellipse(560, 968, 34, 12, rgb("#f3e2bd"))
    C.circle(530, 960, 12, rgb("#f3e2bd"))
    C.circle(530, 976, 12, rgb("#f3e2bd"))
    C.circle(590, 960, 12, rgb("#f3e2bd"))
    C.circle(590, 976, 12, rgb("#f3e2bd"))
    # Whistle on a string, dropped mid-heist.
    C.thick_line(180, 990, 230, 962, 4, rgb("#d9382b"))
    C.ellipse(236, 958, 14, 10, rgb("#c0c8d0"))
    C.circle(244, 958, 4, BROWN_DARK)

# ----------------------------------------------------------------------
# Assemble + gate + write.
# ----------------------------------------------------------------------
def main():
    draw_background()
    draw_counter()
    draw_dog()
    draw_raccoon()
    draw_snacks()

    png = C.downsample_png()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, "entry.png")
        with open(out_path, "wb") as f:
            f.write(png)
    except OSError:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "output")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, "entry.png")
        with open(out_path, "wb") as f:
            f.write(png)
    try:
        os.chmod(out_path, 0o644)
    except OSError:
        pass

    # Gate: whole PNG, 1024x1024, at most 1 MiB.
    assert png[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    assert len(png) <= 1048576, f"PNG too big: {len(png)} bytes"
    print(f"wrote {out_path} ({len(png)} bytes, 1024x1024)")


if __name__ == "__main__":
    main()
