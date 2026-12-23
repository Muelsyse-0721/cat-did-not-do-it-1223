#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

A pure-stdlib procedural illustration: a calm orange tabby sits beside a
freshly tipped coffee mug, halo tilted, one paw raised mid-denial -- with
coffee on that paw and a trail of coffee paw-prints leading from the puddle
straight to the cat. Rendered at 2x and box-downsampled for anti-aliasing,
encoded as PNG with zlib+struct. Writes /output/entry.png (1024x1024).
"""
import math
import os
import struct
import sys
import zlib

SS = 2                      # supersample factor
SIZE = 1024
W = SIZE * SS
H = SIZE * SS


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """RGB framebuffer with scanline shape fills. Coords are in 1024-space."""

    def __init__(self):
        self.p = bytearray(W * H * 3)

    def span(self, y, x0, x1, col, a=255):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0))
        x1 = min(W - 1, int(x1))
        if x1 < x0:
            return
        i = (y * W + x0) * 3
        n = x1 - x0 + 1
        if a >= 255:
            self.p[i:i + n * 3] = bytes(col) * n
        else:
            ia = 255 - a
            p = self.p
            r, g, b = col
            for k in range(i, i + n * 3, 3):
                p[k] = (r * a + p[k] * ia) // 255
                p[k + 1] = (g * a + p[k + 1] * ia) // 255
                p[k + 2] = (b * a + p[k + 2] * ia) // 255

    def rect(self, x, y, w, h, col, a=255):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x * SS, (x + w) * SS - 1, col, a)

    def vgrad(self, x, y, w, h, top, bottom):
        rows = int(h * SS)
        for i in range(rows):
            self.span(int(y * SS) + i, x * SS, (x + w) * SS - 1,
                      lerp(top, bottom, i / max(1, rows - 1)))

    def ellipse(self, cx, cy, rx, ry, col, a=255, rot=0.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        th = math.radians(rot)
        c, s = math.cos(th), math.sin(th)
        ext = math.sqrt((rx * c) ** 2 + (ry * s) ** 2)
        eyt = math.sqrt((rx * s) ** 2 + (ry * c) ** 2)
        A = (c / rx) ** 2 + (s / ry) ** 2
        for yy in range(int(cy - eyt), int(cy + eyt) + 1):
            dy = yy + 0.5 - cy
            B = 2 * dy * s * c * (1 / rx ** 2 - 1 / ry ** 2)
            Cc = dy * dy * ((s / rx) ** 2 + (c / ry) ** 2) - 1
            disc = B * B - 4 * A * Cc
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            self.span(yy, cx + (-B - sq) / (2 * A), cx + (-B + sq) / (2 * A), col, a)

    def poly(self, pts, col, a=255):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            yc = yy + 0.5
            xs = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yc < y2) or (y2 <= yc < y1):
                    xs.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, xs[i], xs[i + 1], col, a)

    def capsule(self, x1, y1, x2, y2, r, col, a=255):
        x1, y1, x2, y2, r = x1 * SS, y1 * SS, x2 * SS, y2 * SS, r * SS
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy or 1.0
        for yy in range(int(min(y1, y2) - r), int(max(y1, y2) + r) + 1):
            # x-extent of the capsule on this row, solved coarsely then trimmed
            for xx in range(int(min(x1, x2) - r), int(max(x1, x2) + r) + 1):
                t = max(0.0, min(1.0, ((xx - x1) * dx + (yy - y1) * dy) / ln2))
                px, py = x1 + t * dx - xx, y1 + t * dy - yy
                if px * px + py * py <= r * r:
                    self.span(yy, xx, xx, col, a)

    def stamp(self, cx, cy, r, col, a=255):
        self.ellipse(cx, cy, r, r, col, a)

    def curve(self, pts, r0, r1, col, a=255, steps=90):
        """Thick cubic Bezier through 4 control points, radius r0 -> r1."""
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
        for i in range(steps + 1):
            t = i / steps
            mt = 1 - t
            x = mt**3 * x0 + 3 * mt * mt * t * x1 + 3 * mt * t * t * x2 + t**3 * x3
            y = mt**3 * y0 + 3 * mt * mt * t * y1 + 3 * mt * t * t * y2 + t**3 * y3
            self.stamp(x, y, r0 + (r1 - r0) * t, col, a)

    def arc(self, cx, cy, rx, ry, a0, a1, r, col, a=255, rot=0.0, steps=80):
        th = math.radians(rot)
        c, s = math.cos(th), math.sin(th)
        for i in range(steps + 1):
            t = math.radians(a0 + (a1 - a0) * i / steps)
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            self.stamp(cx + ex * c - ey * s, cy + ex * s + ey * c, r, col, a)

    def ring(self, cx, cy, rx, ry, thick, col, a=255, rot=0.0):
        self.arc(cx, cy, rx, ry, 0, 360, thick, col, a, rot=rot, steps=140)


def write_png(path, cv):
    """Box-downsample SSx and encode a 1024x1024 RGB PNG."""
    raw = bytearray()
    p = cv.p
    for y in range(SIZE):
        raw.append(0)
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        for x in range(SIZE):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            raw.append((p[i0] + p[i0 + 3] + p[i1] + p[i1 + 3]) >> 2)
            raw.append((p[i0 + 1] + p[i0 + 4] + p[i1 + 1] + p[i1 + 4]) >> 2)
            raw.append((p[i0 + 2] + p[i0 + 5] + p[i1 + 2] + p[i1 + 5]) >> 2)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# ---- palette -------------------------------------------------------------
INK = (74, 44, 26)          # warm dark outline
WALL_T, WALL_B = (250, 231, 199), (238, 205, 160)
TILE, TILE_D, GROUT = (127, 181, 168), (105, 160, 148), (84, 130, 120)
WOOD, WOOD_D, WOOD_L = (176, 122, 74), (138, 90, 52), (205, 155, 102)
CAT, CAT_D, CAT_L = (240, 154, 62), (217, 123, 38), (252, 183, 102)
CREAM = (255, 241, 220)
PINK, NOSE = (244, 164, 164), (231, 110, 120)
MUG, MUG_D, MUG_L = (214, 69, 65), (168, 44, 42), (240, 120, 112)
COFFEE, COFFEE_L = (74, 42, 22), (122, 74, 40)
GOLD, GOLD_L = (245, 197, 66), (255, 230, 140)
WHITE = (255, 255, 255)


def background(cv):
    cv.vgrad(0, 0, 1024, 1024, WALL_T, WALL_B)
    # crooked picture frame, knocked askew (someone was here...)
    cv.poly([(52, 88), (276, 58), (298, 250), (74, 282)], INK)
    cv.poly([(68, 102), (264, 74), (284, 236), (90, 264)], (214, 236, 240))
    cv.ellipse(172, 170, 58, 28, (240, 154, 62), rot=-6)          # fish
    cv.poly([(224, 144), (262, 116), (258, 196)], (217, 123, 38))
    cv.stamp(144, 160, 7, INK)
    # shelf with jars, top right
    cv.rect(640, 196, 330, 16, WOOD_D)
    cv.rect(640, 196, 330, 5, WOOD_L)
    for x, w, h, col in [(668, 58, 92, (196, 120, 80)), (744, 48, 70, (120, 160, 150)),
                         (810, 66, 104, (222, 190, 120)), (892, 52, 78, (170, 110, 130))]:
        cv.rect(x, 196 - h, w, h, col)
        cv.rect(x - 3, 196 - h - 12, w + 6, 14, INK)
        cv.rect(x + 8, 196 - h + 12, 10, h - 26, WHITE, a=70)
    # teal tile backsplash
    cv.rect(0, 330, 1024, 312, TILE)
    for row in range(4):
        y = 330 + row * 78
        if row % 2:
            for col_i in range(8):
                cv.rect(col_i * 128 + 64, y, 128, 78, TILE_D, a=110)
        cv.rect(0, y, 1024, 5, GROUT)
    for col_i in range(9):
        cv.rect(col_i * 128 - 2, 330, 5, 312, GROUT)
    cv.rect(0, 330, 1024, 10, WHITE, a=60)
    # counter: wooden top surface + front face
    cv.rect(0, 642, 1024, 172, WOOD)
    cv.rect(0, 642, 1024, 8, WOOD_L)
    for y in (700, 756):
        cv.rect(0, y, 1024, 4, WOOD_D, a=150)
    for x0, y0 in [(60, 726), (430, 676), (700, 782), (150, 786), (880, 690)]:
        cv.curve([(x0, y0), (x0 + 70, y0 - 8), (x0 + 140, y0 + 8), (x0 + 210, y0)],
                 2.2, 2.2, WOOD_D, a=90, steps=40)
    cv.rect(0, 814, 1024, 210, WOOD_D)
    cv.rect(0, 814, 1024, 7, (104, 66, 38))
    for x in (36, 292, 548, 804):                                 # cabinet doors
        cv.rect(x, 842, 184, 158, (104, 66, 38))
        cv.rect(x + 7, 849, 170, 144, WOOD_D)
        cv.stamp(x + 158, 922, 11, GOLD)
        cv.stamp(x + 155, 918, 4, GOLD_L)


def puddle_and_mug(cv):
    # soft shadows
    cv.ellipse(760, 792, 250, 46, (60, 34, 16), a=70)
    # the spill: one glossy blob with lobes, reaching toward the cat
    for cx, cy, rx, ry, rot in [(745, 762, 235, 52, -3), (585, 788, 130, 34, 4),
                                (880, 736, 120, 38, -8), (660, 726, 110, 30, 6),
                                (505, 806, 70, 20, 2)]:
        cv.ellipse(cx, cy, rx, ry, COFFEE, rot=rot)
    for cx, cy, rx, ry, rot in [(730, 752, 180, 34, -3), (600, 782, 90, 20, 4)]:
        cv.ellipse(cx, cy, rx, ry, COFFEE_L, a=150, rot=rot)
    cv.ellipse(712, 744, 64, 10, WHITE, a=55, rot=-4)            # gloss
    cv.ellipse(858, 726, 36, 7, WHITE, a=50, rot=-8)
    # splash droplets
    for x, y, r in [(540, 748, 9), (575, 720, 6), (930, 700, 8), (962, 742, 6),
                    (640, 688, 6), (488, 782, 7), (905, 788, 7), (700, 800, 6)]:
        cv.stamp(x, y, r, COFFEE)
    # coffee dripping off the counter edge, still falling
    cv.capsule(872, 806, 872, 908, 13, COFFEE)
    cv.ellipse(872, 928, 15, 22, COFFEE)
    cv.ellipse(866, 884, 4, 34, WHITE, a=80)
    cv.capsule(812, 812, 812, 862, 8, COFFEE)
    cv.ellipse(812, 876, 10, 15, COFFEE)
    # steam curls rising off the fresh spill
    for x0, sway in [(706, 30), (812, -26)]:
        cv.curve([(x0, 724), (x0 - sway, 676), (x0 + sway, 640), (x0 - sway // 2, 602)],
                 9, 4, WHITE, a=52, steps=60)

    # ---- the mug, on its side in the puddle, mouth toward the cat --------
    cv.ellipse(782, 758, 140, 30, (60, 34, 16), a=80)            # shadow
    # handle, flipped up in the air
    cv.ring(868, 640, 44, 52, 13, MUG_D, rot=18)
    cv.ring(868, 640, 44, 52, 8, MUG, rot=18)
    # body, resting in the spill
    cv.ellipse(790, 696, 122, 84, MUG_D, rot=-12)
    cv.ellipse(784, 688, 118, 80, MUG, rot=-12)
    cv.ellipse(752, 650, 84, 34, MUG_L, a=170, rot=-18)          # sheen
    cv.arc(790, 696, 104, 66, 200, 335, 9, WHITE, a=200, rot=-12)  # white stripe
    # base ring on the right end
    cv.ellipse(888, 668, 30, 62, MUG_D, rot=-12)
    cv.ellipse(888, 668, 20, 50, (240, 225, 205), rot=-12)
    # open mouth on the left end: rim + dark coffee inside, last of it pouring
    cv.ellipse(684, 724, 40, 72, MUG_D, rot=-12)
    cv.ellipse(684, 724, 33, 64, (250, 240, 228), rot=-12)
    cv.ellipse(688, 728, 26, 54, COFFEE, rot=-12)
    cv.ellipse(680, 704, 10, 22, COFFEE_L, a=180, rot=-12)
    cv.curve([(668, 776), (652, 796), (640, 806), (628, 814)], 10, 7, COFFEE, steps=30)
    cv.ellipse(790, 772, 120, 22, COFFEE, a=120)                  # coffee lapping the mug


def paw_print(cv, cx, cy, rot, scale=1.0, a=215):
    th = math.radians(rot)
    c, s = math.cos(th), math.sin(th)
    def at(dx, dy):
        return cx + (dx * c - dy * s) * scale, cy + (dx * s + dy * c) * scale
    x, y = at(0, 8)
    cv.ellipse(x, y, 14 * scale, 11 * scale, COFFEE, a=a, rot=rot)
    for dx, dy in [(-20, -6), (-7, -16), (7, -16), (20, -6)]:
        x, y = at(dx, dy)
        cv.ellipse(x, y, 5.5 * scale, 7.5 * scale, COFFEE, a=a, rot=rot)


def cat(cv):
    cv.ellipse(365, 828, 215, 40, (60, 34, 16), a=75)            # shadow
    # tail curling around the front, tip dipped in the spill (of course)
    tail = [(212, 756), (200, 826), (330, 856), (518, 840)]
    cv.curve(tail, 34, 26, INK, steps=70)
    cv.curve(tail, 29, 21, CAT, steps=70)
    for x, y in [(246, 824), (336, 848), (438, 846)]:
        cv.capsule(x, y - 17, x + 5, y + 15, 7, CAT_D, a=200)
    cv.ellipse(526, 838, 30, 20, COFFEE, rot=14)                  # coffee-dipped tip
    cv.ellipse(518, 830, 14, 7, COFFEE_L, a=180, rot=14)

    # body: a calm pear, haunches either side
    cv.ellipse(360, 706, 178, 168, INK)
    cv.ellipse(360, 700, 170, 160, CAT)
    cv.ellipse(222, 762, 78, 92, CAT, rot=14)
    cv.ellipse(498, 762, 78, 92, CAT, rot=-14)
    cv.ellipse(360, 728, 104, 118, CREAM)                         # chest/belly
    for x, y, rot in [(242, 672, 24), (238, 718, 30), (480, 672, -24), (484, 718, -30)]:
        cv.capsule(x - 18, y, x + 18, y + (13 if rot > 0 else -13), 7, CAT_D, a=165)
    # one front leg planted, very casually
    cv.capsule(316, 756, 308, 838, 34, INK)
    cv.capsule(316, 756, 308, 838, 29, CAT)
    cv.ellipse(306, 848, 42, 24, INK)
    cv.ellipse(306, 846, 38, 21, CAT_L)
    for dx in (-16, 0, 16):
        cv.capsule(306 + dx, 832, 306 + dx, 850, 3.5, INK, a=170)
    # the other paw raised mid-denial: "who, me?" (coffee still on it)
    cv.capsule(452, 668, 538, 556, 36, INK)
    cv.capsule(452, 668, 538, 556, 31, CAT)
    cv.capsule(498, 600, 522, 578, 9, CAT_D, a=190)
    cv.ellipse(552, 532, 47, 52, INK, rot=-18)
    cv.ellipse(552, 530, 43, 48, CAT_L, rot=-18)
    cv.ellipse(552, 544, 24, 20, PINK, rot=-18)                   # main pad
    for dx, dy in [(-30, -26), (-11, -36), (10, -36), (29, -24)]:
        cv.ellipse(552 + dx, 530 + dy, 10, 13, PINK, rot=-18)
    cv.ellipse(566, 556, 17, 12, COFFEE, a=225, rot=-24)          # caught brown-pawed
    cv.stamp(540, 566, 6, COFFEE, a=225)
    cv.stamp(584, 542, 5, COFFEE, a=225)

    # ears
    for pts, inner in [([(232, 372), (206, 238), (330, 300)], [(244, 344), (232, 272), (302, 308)]),
                       ([(488, 372), (514, 238), (390, 300)], [(476, 344), (488, 272), (418, 308)])]:
        cv.poly(pts, INK)
        cx = sum(p[0] for p in pts) / 3
        cy = sum(p[1] for p in pts) / 3
        cv.poly([(cx + (x - cx) * 0.88, cy + (y - cy) * 0.88) for x, y in pts], CAT)
        cv.poly(inner, PINK)
    # head
    cv.ellipse(360, 438, 172, 150, INK)
    cv.ellipse(360, 432, 164, 143, CAT)
    cv.ellipse(292, 508, 74, 52, CREAM)                           # muzzle cheeks
    cv.ellipse(428, 508, 74, 52, CREAM)
    cv.ellipse(360, 540, 52, 34, CREAM)
    for dx in (-46, 0, 46):                                       # forehead stripes
        cv.capsule(360 + dx, 302, 360 + dx, 344, 8, CAT_D, a=200)
    for x, y, sgn in [(216, 452, 1), (222, 496, 1), (504, 452, -1), (498, 496, -1)]:
        cv.capsule(x, y, x + 44 * sgn, y + 10, 7, CAT_D, a=180)   # cheek stripes
    # raised innocent brows
    cv.arc(298, 392, 46, 26, 195, 330, 6, CAT_D)
    cv.arc(424, 392, 46, 26, 210, 345, 6, CAT_D)
    # huge wide eyes, pupils darting away from the mug (to the left, up)
    for cx in (298, 424):
        cv.ellipse(cx, 446, 47, 56, INK)
        cv.ellipse(cx, 444, 43, 52, WHITE)
        cv.ellipse(cx - 15, 428, 21, 27, (46, 30, 20))
        cv.stamp(cx - 22, 416, 8, WHITE)
        cv.stamp(cx - 6, 442, 4, WHITE)
    # nose + tiny deadpan omega mouth
    cv.poly([(342, 500), (378, 500), (360, 520)], NOSE)
    cv.arc(343, 524, 18, 13, 15, 165, 4.5, INK)
    cv.arc(377, 524, 18, 13, 15, 165, 4.5, INK)
    # whiskers
    for x1, y1, x2, y2 in [(268, 500, 150, 478), (266, 522, 152, 524), (272, 544, 168, 568),
                           (452, 500, 570, 478), (454, 522, 568, 524), (448, 544, 552, 568)]:
        cv.capsule(x1, y1, x2, y2, 3, INK, a=150)

    # tilted halo, because this cat is an angel
    cv.ring(360, 216, 104, 30, 13, GOLD, a=70, rot=-7)
    cv.ring(360, 216, 104, 30, 8, GOLD, rot=-7)
    cv.arc(360, 216, 104, 30, 150, 300, 4, GOLD_L, rot=-7, steps=50)
    for x, y, r in [(216, 196, 15), (512, 178, 12), (486, 262, 9)]:
        cv.poly([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y),
                 (x + r * 0.28, y + r * 0.28), (x, y + r), (x - r * 0.28, y + r * 0.28),
                 (x - r, y), (x - r * 0.28, y - r * 0.28)], GOLD_L)


def evidence(cv):
    # coffee paw-prints: from the puddle, straight to the innocent cat
    for x, y, rot, sc in [(628, 842, -84, 1.2), (542, 868, -100, 1.2),
                          (458, 850, -78, 1.15), (382, 880, -104, 1.1)]:
        paw_print(cv, x, y, rot, sc, a=205)


def main():
    cv = Canvas()
    background(cv)
    puddle_and_mug(cv)
    cat(cv)
    evidence(cv)
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    n = write_png(out, cv)
    print(f"wrote {out}: {SIZE}x{SIZE}, {n} bytes")


if __name__ == "__main__":
    main()
