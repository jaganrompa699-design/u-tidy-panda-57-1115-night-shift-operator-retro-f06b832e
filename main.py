#!/usr/bin/env python3
"""Night Shift Operator: retro-futuristic mission patch.

Pure standard library. Soft vector-like primitives rendered at 2x and
box-downscaled, PNG encoded by hand. Deterministic fixed-seed stars.
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor for anti-aliased edges


def hx(code):
    code = code.lstrip("#")
    return tuple(int(code[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """Tiny software rasterizer: filled shapes, thick strokes, alpha."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def _blend_row(self, y, x0, x1, color, alpha):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        base = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            inv = 255 - alpha
            r, g, b = color
            px = self.px
            for i in range(base, base + n * 3, 3):
                px[i] = (r * alpha + px[i] * inv) // 255
                px[i + 1] = (g * alpha + px[i + 1] * inv) // 255
                px[i + 2] = (b * alpha + px[i + 2] * inv) // 255

    def vgradient(self, top, bottom, y0=0, y1=None):
        y1 = self.h if y1 is None else y1
        span = max(1, y1 - y0)
        for y in range(y0, y1):
            c = mix(top, bottom, (y - y0) / span)
            self._blend_row(y, 0, self.w - 1, c, 255)

    def rect(self, x, y, w, h, color, alpha=255):
        x, y, w, h = (round(v * SS) for v in (x, y, w, h))
        for yy in range(y, y + h):
            self._blend_row(yy, x, x + w - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        cx, cy, rx, ry = (v * SS for v in (cx, cy, rx, ry))
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y + 0.5 - cy) / ry
            if abs(t) >= 1:
                continue
            half = rx * math.sqrt(1 - t * t)
            self._blend_row(y, round(cx - half), round(cx + half), color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rounded_rect(self, x, y, w, h, r, color, alpha=255):
        self.rect(x + r, y, w - 2 * r, h, color, alpha)
        self.rect(x, y + r, w, h - 2 * r, color, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color, alpha)

    def polygon(self, points, color, alpha=255):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            yc = y + 0.5
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yc < y2) or (y2 <= yc < y1):
                    nodes.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._blend_row(y, round(nodes[i]), round(nodes[i + 1]), color, alpha)

    def capsule(self, x1, y1, x2, y2, width, color, alpha=255):
        r = width / 2
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) / 3))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def polyline(self, points, width, color, alpha=255, close=False):
        pts = list(points) + ([points[0]] if close else [])
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                         width, color, alpha)

    def bezier(self, p0, p1, p2, p3, width, color, alpha=255):
        prev = p0
        for i in range(1, 41):
            t = i / 40
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
            self.capsule(prev[0], prev[1], x, y, width, color, alpha)
            prev = (x, y)

    def blob(self, cx, cy, rx, ry, wobble, color, alpha=255, rot=0.0):
        pts = []
        n = len(wobble)
        for i in range(72):
            a = i / 72 * 2 * math.pi
            f = i / 72 * n
            i0, frac = int(f) % n, f - int(f)
            w = wobble[i0] * (1 - frac) + wobble[(i0 + 1) % n] * frac
            x, y = math.cos(a) * rx * w, math.sin(a) * ry * w
            pts.append((cx + x * math.cos(rot) - y * math.sin(rot),
                        cy + x * math.sin(rot) + y * math.cos(rot)))
        self.polygon(pts, color, alpha)

    def ring(self, cx, cy, r, width, color, alpha=255, a0=0.0, a1=2 * math.pi,
             ry=None):
        ry = r if ry is None else ry
        steps = max(8, int(abs(a1 - a0) * r / 4))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + math.cos(a) * r, cy + math.sin(a) * ry)
            if prev is not None:
                self.capsule(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def dashed_ring(self, cx, cy, r, width, color, alpha=255, dashes=64):
        for i in range(dashes):
            a0 = i / dashes * 2 * math.pi
            a1 = a0 + 0.55 / dashes * 2 * math.pi
            self.ring(cx, cy, r, width, color, alpha, a0, a1)

    def star(self, cx, cy, r, color, alpha=255, points=4, rot=0.0, inner=0.32):
        pts = []
        for i in range(points * 2):
            a = rot + i / (points * 2) * 2 * math.pi - math.pi / 2
            rad = r if i % 2 == 0 else r * inner
            pts.append((cx + math.cos(a) * rad, cy + math.sin(a) * rad))
        self.polygon(pts, color, alpha)

    def heart(self, cx, cy, size, color, alpha=255, rot=0.0, squash=1.0,
              lopsided=0.0):
        """Heart from two cubic beziers; lopsided raises/shrinks the right lobe."""
        pts = []
        for (p0, p1, p2, p3) in (
                ((0, 0.32), (-0.62, -0.05), (-0.5, -0.62), (0, -0.28)),
                ((0, -0.28), (0.5, -0.62 - lopsided), (0.62, -0.05 + lopsided * 0.4),
                 (0, 0.32))):
            for i in range(25):
                t = i / 24
                mt = 1 - t
                x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
                y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
                pts.append((x, y * squash))
        out = []
        for x, y in pts:
            out.append((cx + (x * math.cos(rot) - y * math.sin(rot)) * size,
                        cy + (x * math.sin(rot) + y * math.cos(rot)) * size))
        self.polygon(out, color, alpha)

    def downscale(self):
        out = bytearray(W * H * 3)
        src, sw = self.px, self.w
        for y in range(H):
            r0 = (2 * y) * sw * 3
            r1 = r0 + sw * 3
            dst = y * W * 3
            for x in range(W):
                i0 = r0 + 6 * x
                i1 = r1 + 6 * x
                o = dst + 3 * x
                out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3] + 2) >> 2
                out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4] + 2) >> 2
                out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5] + 2) >> 2
        return bytes(out)


class Rng:
    def __init__(self, seed):
        self.s = seed

    def next(self):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return self.s / 0x7FFFFFFF


# Stroke letters on a 4x6 grid. Each letter is a list of strokes.
LETTERS = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(1, 4), (3, 4)]],
    "B": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2), (3, 3), (0, 3)],
          [(3, 3), (4, 4), (4, 5), (3, 6), (0, 6)]],
    "C": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5)]],
    "D": [[(0, 6), (0, 0), (2.6, 0), (4, 1.6), (4, 4.4), (2.6, 6), (0, 6)]],
    "E": [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "F": [[(0, 6), (0, 0), (4, 0)], [(0, 3), (3, 3)]],
    "G": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5),
           (4, 3.4), (2.4, 3.4)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(2, 0), (2, 6)], [(0.6, 0), (3.4, 0)], [(0.6, 6), (3.4, 6)]],
    "J": [[(4, 0), (4, 5), (3, 6), (1, 6), (0, 5)]],
    "K": [[(0, 0), (0, 6)], [(4, 0), (0.4, 3.2)], [(1.4, 2.4), (4, 6)]],
    "L": [[(0, 0), (0, 6), (4, 6)]],
    "M": [[(0, 6), (0, 0), (2, 3), (4, 0), (4, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1),
           (1, 0)]],
    "P": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2.4), (3, 3.4), (0, 3.4)]],
    "Q": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1),
           (1, 0)], [(2.6, 4.4), (4.2, 6.2)]],
    "R": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2.4), (3, 3.4), (0, 3.4)],
          [(2.2, 3.4), (4, 6)]],
    "S": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 2), (1, 3), (3, 3), (4, 4),
           (4, 5), (3, 6), (1, 6), (0, 5)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "U": [[(0, 0), (0, 5), (1, 6), (3, 6), (4, 5), (4, 0)]],
    "V": [[(0, 0), (2, 6), (4, 0)]],
    "W": [[(0, 0), (0.9, 6), (2, 2.6), (3.1, 6), (4, 0)]],
    "X": [[(0, 0), (4, 6)], [(4, 0), (0, 6)]],
    "Y": [[(0, 0), (2, 3), (4, 0)], [(2, 3), (2, 6)]],
    "Z": [[(0, 0), (4, 0), (0, 6), (4, 6)]],
    "0": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1),
           (1, 0)]],
    "1": [[(1, 1.2), (2.4, 0), (2.4, 6)], [(0.8, 6), (3.8, 6)]],
    "2": [[(0, 1.2), (1, 0), (3, 0), (4, 1.2), (4, 2.4), (0, 6), (4, 6)]],
    "3": [[(0, 1), (1, 0), (3, 0), (4, 1.4), (3, 3), (1.6, 3)],
          [(3, 3), (4, 4.6), (3, 6), (1, 6), (0, 5)]],
    "4": [[(2.8, 6), (2.8, 0), (0, 4), (4, 4)]],
    "5": [[(4, 0), (0.4, 0), (0, 2.6), (2.8, 2.4), (4, 3.6), (4, 5),
           (3, 6), (1, 6), (0, 5)]],
    "6": [[(3.6, 0.8), (1.6, 0.4), (0.2, 2.6), (0, 5), (1, 6), (3, 6),
           (4, 5), (4, 3.8), (3, 3), (0.6, 3.4)]],
    "7": [[(0, 0), (4, 0), (1.6, 6)]],
    "8": [[(1.2, 0), (2.8, 0), (3.8, 1.2), (3, 3), (1, 3), (0.2, 1.2),
           (1.2, 0)], [(1, 3), (3, 3), (4, 4.6), (3, 6), (1, 6), (0, 4.6),
           (1, 3)]],
    "9": [[(0.4, 5.2), (2.4, 5.6), (3.8, 3.4), (4, 1), (3, 0), (1, 0),
           (0, 1), (0, 2.2), (1, 3), (3.4, 2.6)]],
    "!": [[(2, 0), (2, 4)]],
    ".": [],
    ":": [],
    "-": [[(0.6, 3), (3.4, 3)]],
    "'": [[(2, 0), (1.8, 1.4)]],
    " ": [],
}


def text_width(text, size):
    return len(text) * size * 1.35 - size * 0.35


def draw_text(cv, text, x, y, size, color, width=5, alpha=255):
    """size is cap height in px; (x, y) is the top-left of the first letter."""
    cx = x
    for ch in text:
        for stroke in LETTERS.get(ch, []):
            for i in range(len(stroke) - 1):
                cv.capsule(cx + stroke[i][0] * size / 6,
                           y + stroke[i][1] * size / 6,
                           cx + stroke[i + 1][0] * size / 6,
                           y + stroke[i + 1][1] * size / 6, width, color, alpha)
        if ch == "!":
            cv.circle(cx + size / 3, y + size * 0.95, width * 0.7, color, alpha)
        if ch == ".":
            cv.circle(cx + size / 3, y + size * 0.95, width * 0.7, color, alpha)
        if ch == ":":
            cv.circle(cx + size / 3, y + size * 0.32, width * 0.7, color, alpha)
            cv.circle(cx + size / 3, y + size * 0.82, width * 0.7, color, alpha)
        cx += size * 1.35 * (2 / 3) + size * 0.35
    return cx


def draw_text_centered(cv, text, cx, y, size, color, width=5, alpha=255):
    # advance per letter in draw_text is size*1.25; letter width is size*2/3
    total = len(text) * size * 1.25 - size * (1.25 - 2 / 3)
    draw_text(cv, text, cx - total / 2, y, size, color, width, alpha)


def draw_arc_text(cv, text, cx, cy, radius, size, color, width=6,
                  center_angle=-math.pi / 2, flip=False, alpha=255):
    """Letters along a circular arc, upright relative to the radius.
    flip=True for bottom arcs so letters read left-to-right, tops inward."""
    advance = size * 1.28
    total = advance * len(text)
    for idx, ch in enumerate(text):
        offset = (idx + 0.5) * advance - total / 2
        if flip:
            a = center_angle - offset / radius
            rot = a - math.pi / 2
        else:
            a = center_angle + offset / radius
            rot = a + math.pi / 2
        px = cx + math.cos(a) * radius
        py = cy + math.sin(a) * radius
        # letter local coords: u right, v down, origin at letter centre
        def place(gx, gy):
            u = (gx - 2) * size / 6
            v = (gy - 3) * size / 6
            return (px + u * math.cos(rot) - v * math.sin(rot),
                    py + u * math.sin(rot) + v * math.cos(rot))
        for stroke in LETTERS.get(ch, []):
            for i in range(len(stroke) - 1):
                p1 = place(*stroke[i])
                p2 = place(*stroke[i + 1])
                cv.capsule(p1[0], p1[1], p2[0], p2[1], width, color, alpha)
        if ch in "!.:":
            p = place(2, 5.7)
            cv.circle(p[0], p[1], width * 0.7, color, alpha)


def speckles(cv, rng, cx, cy, rx, ry, count, color, alpha=220, rmax=5):
    for _ in range(count):
        a = rng.next() * 2 * math.pi
        d = math.sqrt(rng.next())
        cv.circle(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d,
                  1.5 + rng.next() * rmax, color, alpha)


def encode_png(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(
            ">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def save(png):
    try:
        os.makedirs("/output", exist_ok=True)
        with open("/output/entry.png", "wb") as fh:
            fh.write(png)
        print("wrote /output/entry.png", len(png), "bytes")
    except OSError:
        path = os.path.join(os.getcwd(), "entry.png")
        with open(path, "wb") as fh:
            fh.write(png)
        print("wrote", path, len(png), "bytes")


def draw():
    cv = Canvas(W * SS, H * SS)
    rng = Rng(20261217)
    navy = hx("#101c3a")
    deep = hx("#0a1226")
    cream = hx("#f6ead2")
    orange = hx("#f2762e")
    amber = hx("#ffb340")
    teal = hx("#2ec4b6")

    # --- dark flight-suit fabric -------------------------------------------
    cv.vgradient(hx("#16264c"), deep)
    for i in range(-12, 26):  # faint diagonal weave
        cv.capsule(i * 64, 0, i * 64 + 512, 1024, 3, hx("#1d3160"), 70)
    speckles(cv, rng, 512, 512, 510, 510, 90, hx("#8fb7ff"), 90, 2.5)
    for sx, sy, sr in ((90, 120, 16), (934, 96, 20), (110, 920, 18),
                       (928, 908, 15), (70, 512, 12), (958, 512, 12)):
        cv.star(sx, sy, sr, amber, 220)

    # --- the patch itself ----------------------------------------------------
    cv.circle(512, 524, 446, hx("#060b1a"), 160)          # drop shadow
    cv.circle(512, 512, 446, cream)                        # stitched edge base
    cv.dashed_ring(512, 512, 428, 9, hx("#c9b48c"), 255, dashes=72)
    cv.circle(512, 512, 408, navy)                         # lettering band
    cv.ring(512, 512, 408, 6, orange)
    cv.circle(512, 512, 318, orange)                       # inner rim
    cv.circle(512, 512, 306, hx("#14264e"))                # scene field

    # dusk gradient inside the scene disc (concentric, clipped by the disc)
    for r in range(306, 60, -6):
        t = (306 - r) / 246
        cv.circle(512, 512 - t * 60, r, mix(hx("#14264e"), hx("#2a4a86"), t))

    # stars in the scene
    speckles(cv, rng, 512, 420, 280, 210, 78, cream, 200, 3)
    for sx, sy, sr in ((300, 330, 20), (724, 300, 24), (776, 470, 17),
                       (262, 520, 15), (700, 620, 14)):
        cv.star(sx, sy, sr, amber, 240)

    # big crescent moon, upper left (outer arc minus inner arc)
    crescent = []
    for i in range(41):
        a = math.pi * 0.72 + i / 40 * math.pi * 1.56
        crescent.append((338 + math.cos(a) * 86, 356 + math.sin(a) * 86))
    for i in range(40, -1, -1):
        a = math.pi * 0.72 + i / 40 * math.pi * 1.56
        crescent.append((384 + math.cos(a) * 74, 340 + math.sin(a) * 74))
    cv.polygon(crescent, amber)
    cv.circle(292, 398, 12, hx("#e89a2e"), 200)
    cv.circle(288, 330, 9, hx("#e89a2e"), 200)

    # retro horizon stripes across the lower scene
    for i, (yy, col) in enumerate(((700, orange), (728, hx("#e85d3d")),
                                   (754, amber), (778, teal))):
        half = math.sqrt(max(0, 300 ** 2 - (yy - 512) ** 2)) - 8
        cv.rounded_rect(512 - half, yy, half * 2, 13, 6, col, 235)

    # orbit ring around the operator, tilted, with a tiny satellite
    orbit = []
    for i in range(73):
        a = i / 72 * 2 * math.pi
        x, y = math.cos(a) * 272, math.sin(a) * 96
        rot = -0.32
        orbit.append((512 + x * math.cos(rot) - y * math.sin(rot),
                      500 + x * math.sin(rot) + y * math.cos(rot)))
    cv.polyline(orbit, 7, teal, 230, close=True)
    # satellite riding the orbit (upper right)
    cv.rounded_rect(742, 330, 44, 34, 8, cream)
    cv.rect(700, 338, 36, 18, hx("#2a4a86"))
    cv.rect(792, 338, 36, 18, hx("#2a4a86"))
    cv.circle(764, 347, 8, orange)
    cv.capsule(764, 330, 764, 308, 6, cream)
    cv.circle(764, 302, 7, amber)

    # --- the operator: helmet head, glowing visor, headset ------------------
    # shoulders / suit collar
    cv.polygon([(392, 724), (632, 724), (668, 800), (356, 800)], hx("#1d3768"))
    cv.polygon([(392, 724), (632, 724), (644, 762), (380, 762)], teal)
    cv.circle(512, 786, 17, amber)                          # suit badge
    cv.star(512, 786, 12, navy)
    # ear knobs + headset band
    cv.circle(372, 512, 40, orange)
    cv.circle(652, 512, 40, orange)
    cv.circle(372, 512, 19, amber)
    cv.circle(652, 512, 19, amber)
    cv.ring(512, 512, 176, 20, orange, 255, math.pi * 1.08, math.pi * 1.92)
    # helmet shell
    cv.rounded_rect(376, 356, 272, 312, 96, cream)
    cv.ellipse(456, 404, 84, 36, hx("#ffffff"), 150)
    cv.rounded_rect(376, 616, 272, 52, 24, hx("#e3d3ae"))  # chin guard shade
    # visor
    cv.rounded_rect(408, 420, 208, 172, 66, hx("#0d1830"))
    cv.ellipse(472, 458, 66, 26, hx("#2a4a86"), 170)
    # calm glowing eyes, one winking at the night shift
    cv.ellipse(466, 502, 21, 26, amber)
    cv.ellipse(466, 508, 10, 14, navy)
    cv.circle(472, 490, 7, hx("#fff3d4"))
    cv.bezier((532, 506), (548, 488), (572, 488), (586, 506), 13, amber)
    # small confident smile + cheek lights
    cv.bezier((488, 548), (502, 564), (524, 564), (538, 548), 10, teal)
    cv.circle(438, 544, 10, orange, 220)
    cv.circle(588, 544, 10, orange, 220)
    # antenna with a star beacon
    cv.capsule(512, 360, 512, 292, 11, cream)
    cv.circle(512, 282, 30, amber, 90)
    cv.star(512, 282, 27, amber)
    # mic boom from the right ear knob
    cv.bezier((652, 540), (640, 596), (596, 616), (562, 604), 11, orange)
    cv.circle(556, 602, 14, amber)

    # coffee mug orbiting at lower left: fuel of the night shift
    cv.rounded_rect(238, 636, 74, 62, 12, cream)
    cv.ring(322, 667, 22, 11, cream, 255, -math.pi / 2, math.pi / 2)
    cv.rect(238, 636, 74, 16, orange)
    cv.bezier((262, 618), (252, 600), (272, 588), (262, 568), 8, teal, 220)
    cv.bezier((292, 618), (282, 600), (302, 588), (292, 568), 8, teal, 220)
    cv.star(275, 672, 15, navy)

    # --- lettering on the band ------------------------------------------------
    draw_arc_text(cv, "NIGHT SHIFT", 512, 512, 364, 62, cream, 12)
    draw_arc_text(cv, "OPERATOR", 512, 512, 364, 62, amber, 12,
                  center_angle=math.pi / 2, flip=True)
    # side stars + unit marks on the band
    cv.star(148, 512, 26, orange)
    cv.star(876, 512, 26, orange)
    draw_text_centered(cv, "UNIT 07", 512, 730, 27, navy, 6)

    return cv.downscale()


def main():
    save(encode_png(draw()))


if __name__ == "__main__":
    main()
