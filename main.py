#!/usr/bin/env python3
"""Deny Everything -- an editorial cartoon of a golden retriever denying the sofa incident.

Pure standard library: a tiny scanline rasterizer draws the scene into a
supersampled RGB canvas, which is box-filtered down to 1024x1024 and encoded
as a PNG by hand (zlib + struct).  No imaging packages are needed, so the
entry runs anywhere Python 3 runs.

    python3 -P -s main.py            # writes /output/entry.png
    MAKEFUN_OUTPUT_DIR=out python3 -P -s main.py
"""

import math
import os
import struct
import sys
import zlib

W = H = 1024            # the entry image size the gate wants
SS = 2                 # supersample factor: draw at 2048, box-filter to 1024

# --------------------------------------------------------------------------
# palette -- one punchy limited set, editorial cartoon style
# --------------------------------------------------------------------------
INK       = (34, 29, 25)
PAPER     = (247, 240, 225)
WALL      = (236, 221, 194)
WALL_DK   = (222, 204, 172)
FLOOR     = (213, 186, 150)
FLOOR_DK  = (196, 166, 128)
TEAL      = (40, 111, 104)
TEAL_DK   = (24, 71, 67)
TEAL_LT   = (96, 158, 148)
GOLD      = (234, 178, 94)
GOLD_DK   = (200, 138, 56)
GOLD_LT   = (250, 216, 152)
CREAM     = (252, 248, 238)
FLUFF_SH  = (211, 200, 178)
RED       = (190, 58, 48)
RED_DK    = (150, 40, 33)
SILVER    = (176, 176, 170)


# --------------------------------------------------------------------------
# canvas
# --------------------------------------------------------------------------
class Canvas:
    """RGB canvas with flat-colour scanline primitives (all shapes are polygons)."""

    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.px = bytearray(bg * (w * h))

    # -- low level -------------------------------------------------------
    def _span(self, y, x0, x1, color, alpha=1.0):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(math.floor(x0 + 0.5)))
        x1 = min(self.w, int(math.floor(x1 + 0.5)))
        if x1 <= x0:
            return
        px = self.px
        base = (y * self.w + x0) * 3
        if alpha >= 1.0:
            px[base:base + (x1 - x0) * 3] = bytes(color) * (x1 - x0)
        else:
            ia = 1.0 - alpha
            r, g, b = color
            for i in range(base, base + (x1 - x0) * 3, 3):
                px[i]     = int(px[i]     * ia + r * alpha)
                px[i + 1] = int(px[i + 1] * ia + g * alpha)
                px[i + 2] = int(px[i + 2] * ia + b * alpha)

    # -- polygon scanline fill -------------------------------------------
    def polygon(self, pts, color, alpha=1.0):
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = max(0, int(min(ys))), min(self.h - 1, int(max(ys)) + 1)
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % n]
                if (ay <= yc < by) or (by <= yc < ay):
                    xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, xs[i], xs[i + 1], color, alpha)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        self.polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], color, alpha)

    def rrect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        pts = []
        corners = [(x1 - r, y0 + r, -90, 0), (x1 - r, y1 - r, 0, 90),
                   (x0 + r, y1 - r, 90, 180), (x0 + r, y0 + r, 180, 270)]
        for cx, cy, a0, a1 in corners:
            for k in range(7):
                a = math.radians(a0 + (a1 - a0) * k / 6)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.polygon(pts, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0, n=48):
        pts = []
        cr, sr = math.cos(rot), math.sin(rot)
        for i in range(n):
            t = 2 * math.pi * i / n
            x, y = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
        self.polygon(pts, color, alpha)

    def stroke(self, pts, width, color, alpha=1.0):
        """Round-capped polyline of the given width."""
        r = width / 2.0
        for i in range(len(pts) - 1):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            dx, dy = bx - ax, by - ay
            d = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / d * r, dx / d * r
            self.polygon([(ax + nx, ay + ny), (bx + nx, by + ny),
                          (bx - nx, by - ny), (ax - nx, ay - ny)], color, alpha)
        for (x, y) in pts:
            self.ellipse(x, y, r, r, color, alpha, n=16)

    def outline(self, pts, width, color):
        self.stroke(list(pts) + [pts[0]], width, color)

    def dots(self, x0, y0, x1, y1, step, r, color, alpha=1.0):
        y = y0
        row = 0
        while y < y1:
            x = x0 + (step / 2 if row % 2 else 0)
            while x < x1:
                self.ellipse(x, y, r, r, color, alpha, n=10)
                x += step
            y += step
            row += 1

    # -- output ----------------------------------------------------------
    def downsample(self):
        out = Canvas(self.w // SS, self.h // SS, (0, 0, 0))
        dst, src = out.px, self.px
        dw, sw = out.w, self.w
        n = SS * SS
        for y in range(out.h):
            for x in range(dw):
                r = g = b = 0
                for sy in range(SS):
                    base = ((y * SS + sy) * sw + x * SS) * 3
                    for sx in range(SS):
                        i = base + sx * 3
                        r += src[i]
                        g += src[i + 1]
                        b += src[i + 2]
                j = (y * dw + x) * 3
                dst[j] = r // n
                dst[j + 1] = g // n
                dst[j + 2] = b // n
        return out


# --------------------------------------------------------------------------
# hand-lettered stroke font (5x7 grid, y grows downward)
# --------------------------------------------------------------------------
GLYPHS = {
    'A': [[(0, 6), (2, 0), (4, 6)], [(1, 4), (3, 4)]],
    'D': [[(0, 0), (0, 6), (2, 6), (4, 4), (4, 2), (2, 0), (0, 0)]],
    'E': [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    'F': [[(4, 0), (0, 0), (0, 6)], [(0, 3), (3, 3)]],
    'G': [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5), (4, 3), (2, 3)]],
    'H': [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    'I': [[(1, 0), (3, 0)], [(2, 0), (2, 6)], [(1, 6), (3, 6)]],
    'M': [[(0, 6), (0, 0), (2, 3), (4, 0), (4, 6)]],
    'N': [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    'O': [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0)]],
    'R': [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2), (3, 3), (0, 3)], [(2, 3), (4, 6)]],
    'S': [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 2), (1, 3), (3, 3), (4, 4), (4, 5), (3, 6), (1, 6), (0, 5)]],
    'T': [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    'V': [[(0, 0), (2, 6), (4, 0)]],
    'Y': [[(0, 0), (2, 3), (4, 0)], [(2, 3), (2, 6)]],
    '?': [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 2), (2, 4), (2, 4.6)], [(2, 6), (2, 6.01)]],
    '.': [[(2, 6), (2, 6.01)]],
    ' ': [],
}
ADVANCE = 6  # grid units per character cell


def text_width(s, scale):
    return len(s) * ADVANCE * scale - scale


def draw_text(cv, s, x, y, scale, color, lw):
    cx = x
    for ch in s.upper():
        glyph = GLYPHS.get(ch)
        if glyph is None:
            cx += ADVANCE * scale
            continue
        for path in glyph:
            pts = [(cx + px * scale, y + py * scale) for px, py in path]
            if len(pts) == 1:
                pts = pts * 2
            cv.stroke(pts, lw, color)
        cx += ADVANCE * scale


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------
def catmull(points, samples=12, closed=True):
    """Smooth a coarse control polygon into a dense one (Catmull-Rom)."""
    p = list(points)
    out = []
    n = len(p)
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = p[(i - 1) % n] if closed else p[max(0, i - 1)]
        p1 = p[i]
        p2 = p[(i + 1) % n] if closed else p[min(n - 1, i + 1)]
        p3 = p[(i + 2) % n] if closed else p[min(n - 1, i + 2)]
        for k in range(samples):
            t = k / samples
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    return out


def blob(cv, ctrl, color, ink=None, ink_w=7):
    pts = catmull(ctrl)
    cv.polygon(pts, color)
    if ink:
        cv.outline(pts, ink_w, ink)
    return pts


def puff(cv, cx, cy, r, fill, shade, wobble=0.13, lobes=7, phase=0.0):
    """A scalloped cartoon fluff puff."""
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        rr = r * (1 + wobble * math.sin(lobes * t + phase))
        pts.append((cx + rr * math.cos(t), cy + rr * math.sin(t)))
    cv.polygon(pts, fill)
    cv.outline(pts, 3, shade)


# --------------------------------------------------------------------------
# the scene
# --------------------------------------------------------------------------
def draw_room(cv):
    cv.rect(0, 0, 1024, 800, WALL)
    cv.rect(0, 800, 1024, 1024, FLOOR)
    # baseboard
    cv.rect(0, 772, 1024, 800, WALL_DK)
    cv.stroke([(0, 772), (1024, 772)], 5, INK)
    cv.stroke([(0, 800), (1024, 800)], 5, INK)
    # wallpaper texture: sparse dots in the corners
    cv.dots(0, 0, 300, 150, 22, 3.5, WALL_DK)
    cv.dots(724, 0, 1024, 120, 22, 3.5, WALL_DK)
    # floor boards
    for y in (860, 930, 1000):
        cv.stroke([(0, y), (1024, y)], 3, FLOOR_DK)
    # picture frame, knocked askew by the blast
    cx, cy, w, h, a = 830, 170, 78, 58, math.radians(-9)
    corners = [(-w, -h), (w, -h), (w, h), (-w, h)]
    ca, sa = math.cos(a), math.sin(a)
    rot = [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in corners]
    cv.polygon(rot, INK)
    inner = [(cx + x * ca - y * sa, cy + x * sa + y * ca)
             for x, y in [(-w + 10, -h + 10), (w - 10, -h + 10), (w - 10, h - 10), (-w + 10, h - 10)]]
    cv.polygon(inner, PAPER)
    # a tiny landscape inside the frame: sun + hills
    cv.ellipse(cx + 24, cy - 18, 9, 9, GOLD)
    cv.ellipse(cx - 10, cy + 18, 42, 16, TEAL_LT)
    cv.ellipse(cx + 30, cy + 22, 36, 13, TEAL)
    # nail + wire above frame
    cv.stroke([(cx, cy - h - 4), (cx, cy - h - 16)], 3, INK)
    cv.ellipse(cx, cy - h - 18, 4, 4, INK)


def draw_sofa_back(cv):
    # backrest
    cv.rrect(168, 428, 856, 672, 42, TEAL)
    cv.stroke([(190, 660), (186, 470), (512, 428), (838, 470), (834, 660)], 7, INK)
    # back piping
    cv.stroke([(210, 480), (210, 620)], 4, TEAL_DK)
    cv.stroke([(814, 480), (814, 620)], 4, TEAL_DK)


def draw_sofa_front(cv):
    # seat
    cv.rrect(140, 636, 884, 776, 26, TEAL)
    cv.rect(140, 636, 884, 690, TEAL_LT)
    cv.stroke([(140, 690), (884, 690)], 4, TEAL_DK)
    # arms
    cv.rrect(104, 540, 232, 780, 48, TEAL)
    cv.rrect(792, 540, 920, 780, 48, TEAL)
    cv.ellipse(168, 566, 52, 26, TEAL_LT)
    cv.ellipse(856, 566, 52, 26, TEAL_LT)
    # legs
    for lx in (216, 768):
        cv.polygon([(lx, 770), (lx + 34, 770), (lx + 26, 812), (lx + 8, 812)], GOLD_DK)
        cv.outline([(lx, 770), (lx + 34, 770), (lx + 26, 812), (lx + 8, 812)], 5, INK)
    # intact side cushions
    cv.rrect(252, 604, 462, 682, 22, TEAL_LT)
    cv.rrect(562, 604, 772, 682, 22, TEAL_LT)
    for x0 in (252, 562):
        cv.stroke([(x0 + 24, 620), (x0 + 180, 620)], 3, TEAL_DK)
    # shadow under the sofa
    cv.ellipse(512, 816, 372, 20, INK, 0.18)


def draw_burst(cv):
    # the middle cushion has lost the argument: two torn halves pinned under the dog
    left = [(430, 664), (404, 648), (418, 632), (398, 620), (424, 610), (412, 596), (444, 596), (470, 648)]
    cv.polygon(catmull(left), TEAL)
    cv.outline(catmull(left), 5, INK)
    right = [(594, 664), (620, 648), (606, 632), (626, 620), (600, 610), (612, 596), (580, 596), (554, 648)]
    cv.polygon(catmull(right), TEAL)
    cv.outline(catmull(right), 5, INK)
    # zigzag seam across the gap
    cv.stroke([(452, 620), (470, 636), (488, 618), (506, 640), (524, 620), (542, 638), (560, 618), (574, 634)], 5, INK)
    # the spring that got away
    for k in range(3):
        y = 580 + k * 16
        cv.ellipse(664, y, 30, 10, SILVER)
        cv.outline([(634, y), (664, y - 10), (694, y), (664, y + 10)], 4, INK)
        cv.stroke([(644, y - 3), (656, y - 6)], 2, CREAM)
    cv.stroke([(664, 544), (664, 572)], 5, INK)
    # fluff squeezing out of the seam
    for cx, cy, r, ph in [(470, 630, 20, 0.4), (530, 646, 16, 1.4), (560, 628, 18, 2.4)]:
        puff(cv, cx, cy, r, CREAM, FLUFF_SH, lobes=5, phase=ph)
    # motion strands
    for x0, y0, x1, y1 in [(492, 612, 484, 578), (520, 606, 524, 570), (546, 614, 556, 582)]:
        cv.stroke([(x0, y0), ((x0 + x1) / 2 + 4, (y0 + y1) / 2), (x1, y1)], 3, FLUFF_SH)
        cv.ellipse(x1, y1, 4, 4, CREAM)


def draw_fluff_back(cv):
    # the cloud erupting from behind the dog
    puffs = [(352, 520, 78, 0.4), (398, 452, 92, 1.2), (470, 408, 74, 2.2),
             (556, 402, 80, 0.7), (628, 442, 88, 1.9), (668, 516, 74, 0.1),
             (430, 520, 66, 2.8), (588, 508, 70, 1.4)]
    for cx, cy, r, ph in puffs:
        puff(cv, cx, cy, r, CREAM, FLUFF_SH, phase=ph)
    # comic sparks around the blast
    for (x, y, dx, dy) in [(300, 420, -18, -10), (700, 380, 16, -12), (720, 470, 20, 4)]:
        cv.stroke([(x, y), (x + dx, y + dy)], 5, INK)


def draw_dog(cv):
    # soft shadow under the dog, grounding it on the seat
    cv.ellipse(512, 690, 132, 16, INK, 0.16)
    # tail, curled up behind on the seat
    blob(cv, [(688, 664), (718, 636), (752, 646), (746, 676), (712, 690)], GOLD, INK, 6)
    cv.ellipse(744, 650, 12, 9, GOLD_LT)
    cv.stroke([(760, 626), (774, 616)], 4, INK)
    cv.stroke([(766, 640), (782, 636)], 4, INK)

    # haunches
    blob(cv, [(398, 578), (420, 532), (462, 546), (468, 606), (446, 646), (404, 636)], GOLD, INK, 6)
    blob(cv, [(626, 578), (604, 532), (562, 546), (556, 606), (578, 646), (620, 636)], GOLD, INK, 6)

    # torso / chest
    chest = [(468, 430), (556, 430), (586, 480), (592, 560), (570, 620), (454, 620), (432, 560), (438, 480)]
    blob(cv, chest, GOLD, INK, 7)
    cv.ellipse(512, 560, 62, 56, GOLD_LT)

    # front legs, planted together
    for lx in (476, 548):
        cv.stroke([(lx, 566), (lx, 664)], 34, GOLD)
        cv.stroke([(lx - 17, 566), (lx - 17, 664)], 5, INK)
        cv.stroke([(lx + 17, 566), (lx + 17, 664)], 5, INK)
        cv.ellipse(lx, 672, 26, 15, GOLD_LT)
        cv.outline(catmull([(lx - 26, 672), (lx - 10, 686), (lx + 10, 686), (lx + 26, 672)]), 4, INK)
        cv.stroke([(lx - 6, 678), (lx - 6, 684)], 3, INK)
        cv.stroke([(lx + 6, 678), (lx + 6, 684)], 3, INK)

    # ears: soft retriever flaps, feathered at the tip
    blob(cv, [(424, 300), (398, 326), (390, 380), (402, 418), (426, 410), (434, 352)], GOLD_DK, INK, 6)
    blob(cv, [(600, 300), (626, 326), (634, 380), (622, 418), (598, 410), (590, 352)], GOLD_DK, INK, 6)
    cv.stroke([(398, 396), (404, 410)], 3, GOLD)
    cv.stroke([(626, 396), (620, 410)], 3, GOLD)

    # head
    blob(cv, [(512, 236), (584, 252), (614, 312), (612, 366), (570, 414), (512, 424),
              (454, 414), (412, 366), (410, 312), (440, 252)], GOLD, INK, 7)

    # muzzle
    cv.ellipse(512, 384, 74, 47, GOLD_LT)
    cv.outline(catmull([(438, 384), (468, 428), (512, 436), (556, 428), (586, 384)]), 4, GOLD_DK)

    # nose
    cv.ellipse(512, 354, 28, 19, INK)
    cv.ellipse(503, 347, 7, 5, CREAM)

    # mouth: a small, extremely innocent smile
    cv.stroke([(486, 392), (512, 402), (540, 390)], 5, INK)
    cv.stroke([(540, 390), (550, 394)], 4, INK)
    # tongue, happily out
    cv.ellipse(534, 410, 13, 10, RED)
    cv.stroke([(534, 416), (534, 422)], 3, RED_DK)
    cv.stroke([(528, 412), (528, 416)], 2, RED_DK)

    # eyes: half-lidded, looking anywhere but at the sofa
    for ex, px in ((486, 479), (538, 531)):
        cv.ellipse(ex, 320, 21, 19, CREAM)
        cv.ellipse(px, 322, 9, 9, INK)
        cv.ellipse(px - 3, 318, 3, 3, CREAM)
        # heavy upper lid
        cv.polygon(catmull([(ex - 22, 308), (ex, 300), (ex + 22, 308), (ex + 22, 316), (ex, 310), (ex - 22, 316)]), GOLD)
        cv.stroke([(ex - 22, 314), (ex, 308), (ex + 22, 314)], 5, INK)

    # brows: one arched high, one flat -- the "who, me?" spread
    cv.stroke([(462, 282), (486, 270), (510, 280)], 9, INK)
    cv.stroke([(516, 284), (540, 284), (562, 282)], 9, INK)

    # collar and tag
    cv.stroke([(456, 416), (512, 432), (568, 416)], 16, RED)
    cv.outline(catmull([(452, 408), (512, 428), (572, 408), (568, 428), (512, 448), (456, 428)]), 3, RED_DK)
    cv.ellipse(512, 444, 12, 12, GOLD)
    cv.ellipse(512, 444, 6, 6, GOLD_DK)

    # fluff on the suspect: head tuft, ear, muzzle
    puff(cv, 384, 414, 11, CREAM, FLUFF_SH, wobble=0.09, lobes=6, phase=1)
    puff(cv, 556, 374, 9, CREAM, FLUFF_SH, wobble=0.08, lobes=5, phase=2)


def draw_fluff_front(cv):
    # drifting bits in the air
    for cx, cy, r, ph in [(238, 320, 26, 0.3), (292, 222, 18, 1.1), (704, 300, 22, 2.4),
                         (762, 402, 16, 0.8), (196, 470, 20, 1.6), (822, 540, 14, 2.9),
                         (610, 250, 14, 1.9), (330, 600, 14, 0.2), (640, 700, 18, 1.3),
                         (400, 720, 12, 2.6), (300, 850, 24, 0.9), (716, 872, 18, 1.7),
                         (186, 916, 14, 2.2), (878, 620, 16, 0.4)]:
        puff(cv, cx, cy, r, CREAM, FLUFF_SH, lobes=5, phase=ph)


def draw_balloon(cv):
    cx, cy, rx, ry = 402, 170, 196, 74
    cv.ellipse(cx, cy, rx, ry, CREAM)
    tail = [(cx + 28, cy + ry - 14), (cx + 44, cy + ry - 4), (cx + 70, 362), (cx + 48, 366)]
    cv.polygon(tail, CREAM)
    cv.stroke(tail + [tail[0]], 4, INK)
    cv.ellipse(cx, cy, rx, ry, CREAM, 0.0)
    # re-draw outline only
    pts = [(cx + rx * math.cos(2 * math.pi * i / 60), cy + ry * math.sin(2 * math.pi * i / 60)) for i in range(60)]
    cv.outline(pts, 5, INK)
    s1, s2 = 'SOFA?', 'NEVER SEEN IT.'
    sc = 5.0
    draw_text(cv, s1, cx - text_width(s1, sc) / 2, 138, sc, INK, sc * 1.15)
    draw_text(cv, s2, cx - text_width(s2, sc) / 2, 186, sc, INK, sc * 1.15)


def draw_caption(cv):
    cv.rrect(232, 884, 792, 972, 10, CREAM)
    cv.outline(catmull([(232, 910), (232, 884), (792, 884), (792, 972), (232, 972)],
                       samples=4, closed=True), 6, INK)
    s = 'DENY EVERYTHING'
    sc = 6.6
    draw_text(cv, s, 512 - text_width(s, sc) / 2, 906, sc, INK, sc * 1.05)


# --------------------------------------------------------------------------
# PNG output
# --------------------------------------------------------------------------
def write_png(path, w, h, rgb):
    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data
                + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF))

    stride = w * 3
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(bytes(raw), 9))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)


def main():
    cv = Canvas(W * SS, H * SS, PAPER)

    # everything is authored in 1024-space and scaled up for supersampling
    class View:
        def __init__(self, c):
            self.c = c

        def __getattr__(self, name):
            fn = getattr(self.c, name)
            if name in ('polygon', 'ellipse', 'dots', 'stroke', 'outline', 'rect', 'rrect'):
                def wrap(*a, **k):
                    a = list(a)
                    if name in ('polygon', 'stroke', 'outline'):
                        a[0] = [(x * SS, y * SS) for x, y in a[0]]
                        if name != 'polygon':
                            a[1] = a[1] * SS
                    elif name in ('ellipse', 'dots'):
                        if name == 'ellipse':
                            a[0] *= SS; a[1] *= SS; a[2] *= SS; a[3] *= SS
                        else:
                            a[0] *= SS; a[1] *= SS; a[2] *= SS; a[3] *= SS; a[4] *= SS; a[5] *= SS
                    elif name in ('rect', 'rrect'):
                        a[0] *= SS; a[1] *= SS; a[2] *= SS; a[3] *= SS
                        if name == 'rrect':
                            a[4] *= SS
                    return fn(*a, **k)
                return wrap
            return fn

    v = View(cv)
    draw_room(v)
    draw_sofa_back(v)
    draw_fluff_back(v)
    draw_sofa_front(v)
    draw_burst(v)
    draw_dog(v)
    draw_fluff_front(v)
    draw_balloon(v)
    draw_caption(v)

    small = cv.downsample()
    out_dir = os.environ.get('MAKEFUN_OUTPUT_DIR') or '/output'
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        out_dir = '.'
    path = os.path.join(out_dir, 'entry.png')
    write_png(path, small.w, small.h, small.px)
    print('wrote', path, os.path.getsize(path), 'bytes')


if __name__ == '__main__':
    main()
