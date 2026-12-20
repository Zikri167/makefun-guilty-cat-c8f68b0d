#!/usr/bin/env python3
"""Caught Red-Handed: The Guilty Cat.

A flat picture-book scene drawn with a tiny stdlib rasterizer:
an orange tabby caught beside a toppled coffee mug, one paw up in
protest, the other still dripping over the spill.  Rendered at 2x
and box-downsampled to a 1024x1024 PNG.  Deterministic, offline.
"""

import math
import os
import struct
import zlib

S = 2                # supersampling factor
W = 1024 * S
H = 1024 * S

# ---- palette -------------------------------------------------------------
INK = (59, 36, 22)          # warm dark outline
CREAM_WALL = (248, 233, 199)
STRIPE_WALL = (240, 217, 172)
WOOD = (166, 106, 59)
WOOD_DARK = (133, 79, 41)
WOOD_LIGHT = (186, 128, 79)
ORANGE = (245, 154, 60)
ORANGE_DARK = (217, 116, 36)
TABBY = (190, 92, 28)
CREAM_FUR = (255, 240, 214)
PINK = (244, 143, 160)
PINK_DEEP = (232, 106, 133)
RED = (217, 58, 46)
RED_DARK = (168, 36, 30)
COFFEE = (74, 42, 24)
COFFEE_LIGHT = (122, 74, 40)
BLUE_SWEAT = (96, 184, 232)
WHITE = (255, 253, 248)
GRAY = (168, 172, 178)
GRAY_DARK = (116, 120, 128)


class Canvas:
    """Minimal RGB rasterizer; coordinates are in 1024-space."""

    def __init__(self):
        self.buf = bytearray(W * H * 3)

    def _span(self, y, x0, x1, color):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W, x1)
        if x1 <= x0:
            return
        i = (y * W + x0) * 3
        self.buf[i:i + (x1 - x0) * 3] = bytes(color) * (x1 - x0)

    def rect(self, x, y, w, h, color):
        x0, x1 = int(x * S), int((x + w) * S)
        for yy in range(int(y * S), int((y + h) * S)):
            self._span(yy, x0, x1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, int(cx - dx), int(cx + dx), color)

    def ellipse_o(self, cx, cy, rx, ry, fill, outline=INK, ow=5):
        self.ellipse(cx, cy, rx, ry, outline)
        self.ellipse(cx, cy, rx - ow, ry - ow, fill)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def poly(self, pts, color):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i]), int(xs[i + 1]), color)

    def line(self, p1, p2, width, color):
        (x1, y1), (x2, y2) = p1, p2
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
        self.circle(x1, y1, width / 2, color)
        self.circle(x2, y2, width / 2, color)

    def polyline(self, pts, width, color):
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, width, color)

    def poly_o(self, pts, fill, outline=INK, ow=5):
        self.poly(pts, fill)
        self.polyline(list(pts) + [pts[0]], ow, outline)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 6))
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            self.circle(cx + rx * math.cos(a), cy + ry * math.sin(a),
                        width / 2, color)

    def rrect(self, x, y, w, h, r, fill, outline=INK, ow=5):
        self.rect(x + r, y, w - 2 * r, h, fill)
        self.rect(x, y + r, w, h - 2 * r, fill)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, fill)
        if outline:
            self.line((x + r, y), (x + w - r, y), ow, outline)
            self.line((x + r, y + h), (x + w - r, y + h), ow, outline)
            self.line((x, y + r), (x, y + h - r), ow, outline)
            self.line((x + w, y + r), (x + w, y + h - r), ow, outline)
            self.arc(x + r, y + r, r, r, 180, 270, ow, outline)
            self.arc(x + w - r, y + r, r, r, 270, 360, ow, outline)
            self.arc(x + w - r, y + h - r, r, r, 0, 90, ow, outline)
            self.arc(x + r, y + h - r, r, r, 90, 180, ow, outline)

    def rot_ellipse(self, cx, cy, rx, ry, deg, color):
        a = math.radians(deg)
        pts = []
        for i in range(48):
            t = 2 * math.pi * i / 48
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * math.cos(a) - ey * math.sin(a),
                        cy + ex * math.sin(a) + ey * math.cos(a)))
        self.poly(pts, color)
        return pts

    def heart(self, cx, cy, size, color):
        self.circle(cx - size * 0.42, cy - size * 0.28, size * 0.46, color)
        self.circle(cx + size * 0.42, cy - size * 0.28, size * 0.46, color)
        self.poly([(cx - size * 0.82, cy - size * 0.05),
                   (cx + size * 0.82, cy - size * 0.05),
                   (cx, cy + size * 0.95)], color)

    def drop(self, cx, cy, size, color, outline=INK, tilt=0):
        """Teardrop: round bottom, point at top, optional sideways lean."""
        if outline:
            self.drop(cx, cy, size + 4, outline, outline=None, tilt=tilt)
        self.circle(cx, cy + size * 0.35, size * 0.62, color)
        self.poly([(cx - size * 0.55, cy + size * 0.25),
                   (cx + size * 0.55, cy + size * 0.25),
                   (cx + tilt, cy - size)], color)


# ---- tiny 5x7 bitmap font (only the letters this scene needs) ------------
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    " ": ["....."] * 7,
}


def text_width(s, px):
    return len(s) * 6 * px - px


def draw_text(cv, s, cx, y, px, color):
    x = cx - text_width(s, px) / 2
    for ch in s:
        glyph = FONT[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == "#":
                    cv.rect(x + col * px, y + row * px, px, px, color)
        x += 6 * px


# ---- scene ---------------------------------------------------------------

def draw_room(cv):
    cv.rect(0, 0, 1024, 1024, CREAM_WALL)
    for x in range(0, 1024, 128):                     # soft wall stripes
        cv.rect(x, 0, 58, 680, STRIPE_WALL)
    # framed fish picture, upper left
    cv.rrect(42, 36, 196, 128, 10, WHITE, INK, 6)
    cv.rect(56, 50, 168, 100, (196, 231, 240))
    cv.ellipse(140, 100, 52, 30, (64, 150, 205))      # fish body
    cv.poly([(188, 100), (222, 74), (222, 126)], (64, 150, 205))
    cv.circle(112, 92, 7, WHITE)
    cv.circle(110, 92, 3.5, INK)
    cv.arc(88, 104, 10, 8, -70, 70, 4, (40, 110, 160))
    for bx, by, br in ((196, 66, 7), (208, 84, 5), (86, 66, 6)):
        cv.ellipse_o(bx, by, br, br, (220, 244, 250), (120, 190, 220), 2)
    # little shelf with jars under the picture
    cv.rect(30, 186, 292, 16, WOOD_DARK)
    cv.rect(30, 186, 292, 6, WOOD_LIGHT)
    cv.poly([(58, 202), (84, 202), (58, 232)], WOOD_DARK)
    cv.poly([(268, 202), (294, 202), (294, 232)], WOOD_DARK)
    cv.rrect(252, 128, 52, 58, 8, (250, 214, 120), INK, 4)   # honey jar
    cv.rect(258, 118, 40, 14, RED)
    cv.ellipse(278, 158, 13, 16, (240, 176, 60))
    # tabletop, bottom ~35%
    cv.rect(0, 668, 1024, 356, WOOD)
    cv.rect(0, 668, 1024, 14, WOOD_LIGHT)
    cv.line((0, 668), (1024, 668), 7, INK)
    for y in (752, 842, 932):
        cv.line((0, y), (1024, y), 4, WOOD_DARK)
    for x, y in ((180, 752), (560, 842), (880, 752), (340, 932), (760, 932)):
        cv.line((x, y), (x, y + 90), 4, WOOD_DARK)


def draw_puddle(cv):
    # coffee spreading from the mug mouth toward the viewer
    cv.poly([(618, 792), (700, 812), (790, 896), (700, 946),
             (596, 908), (588, 838)], COFFEE)
    cv.ellipse(792, 928, 222, 78, COFFEE)
    cv.ellipse(648, 884, 138, 56, COFFEE)
    cv.ellipse(912, 884, 104, 52, COFFEE)
    cv.ellipse(738, 916, 96, 25, (105, 64, 36))       # glossy sheen
    cv.ellipse(884, 946, 58, 15, (105, 64, 36))
    cv.ellipse(664, 896, 42, 12, (105, 64, 36))
    # splash droplets flung around the spill
    for x, y, r in ((560, 852, 13), (530, 900, 9), (586, 940, 10),
                    (980, 800, 11), (1002, 862, 8), (946, 972, 12),
                    (540, 800, 7), (1010, 930, 9)):
        cv.circle(x, y, r, COFFEE)
    # spoon resting in the puddle
    cv.line((836, 886), (948, 952), 17, GRAY_DARK)
    cv.line((836, 886), (948, 952), 11, GRAY)
    pts = cv.rot_ellipse(822, 880, 34, 22, 32, GRAY_DARK)
    cv.rot_ellipse(822, 880, 28, 16, 32, GRAY)
    cv.rot_ellipse(818, 876, 17, 9, 32, (205, 210, 216))
    # scattered coffee beans
    for x, y, a in ((520, 962, 30), (574, 986, -20), (986, 992, 45),
                    (640, 978, 10), (500, 918, 60), (952, 824, -35)):
        cv.rot_ellipse(x, y, 17, 11, a, (92, 54, 30))
        rad = math.radians(a)
        cv.line((x - 12 * math.cos(rad), y - 12 * math.sin(rad)),
                (x + 12 * math.cos(rad), y + 12 * math.sin(rad)),
                4, COFFEE)


def draw_mug(cv):
    # handle loop rising above the body (drawn first, body covers its feet)
    cv.arc(856, 676, 68, 46, 180, 360, 32, INK)
    cv.arc(856, 676, 68, 46, 180, 360, 19, RED)
    cv.arc(856, 676, 68, 46, 215, 305, 7, (240, 120, 105))
    # body lying on its side, mouth to the left, slight tilt
    body = [(662, 662), (938, 648), (938, 842), (662, 856)]
    cv.poly_o(body, RED, INK, 7)
    cv.poly([(662, 662), (938, 648), (938, 690), (662, 704)],
            (240, 120, 105))                          # top sheen band
    # cream label band with heart + COFFEE, fully inside the body
    cv.poly([(752, 656), (902, 652), (902, 846), (752, 850)],
            (255, 243, 219))
    cv.line((752, 656), (752, 850), 5, INK)
    cv.line((902, 652), (902, 846), 5, INK)
    cv.heart(827, 712, 38, RED)
    draw_text(cv, "COFFEE", 827, 766, 3.9, RED_DARK)
    # base disc on the right
    cv.ellipse_o(940, 745, 36, 97, RED_DARK, INK, 6)
    cv.ellipse(940, 745, 18, 72, (140, 28, 24))
    # open mouth on the left, brimming with coffee
    cv.ellipse_o(662, 759, 54, 97, (255, 243, 219), INK, 7)
    cv.ellipse(662, 759, 42, 84, COFFEE)
    cv.ellipse(650, 724, 20, 40, COFFEE_LIGHT)
    cv.arc(662, 759, 42, 84, 130, 235, 7, (200, 150, 100))


def draw_cat(cv):
    # tail curling round the left side on the table
    tail = [(232, 858), (142, 888), (72, 864), (56, 802), (82, 760)]
    cv.polyline(tail, 54, INK)
    cv.polyline(tail, 42, ORANGE)
    for p1, p2 in (((158, 862), (150, 898)), ((92, 840), (76, 872)),
                   ((58, 796), (84, 788))):
        cv.line(p1, p2, 13, TABBY)
    # hind legs splayed at the base
    cv.ellipse_o(196, 846, 102, 68, ORANGE, INK, 6)
    cv.ellipse_o(516, 846, 102, 68, ORANGE, INK, 6)
    for x in (150, 196, 242, 470, 516, 562):          # toe separations
        cv.line((x, 884), (x, 906), 5, TABBY)
    # torso
    cv.ellipse_o(356, 716, 188, 202, ORANGE, INK, 7)
    for p1, p2 in (((196, 660), (244, 676)), ((192, 724), (242, 736)),
                   ((516, 660), (468, 676)), ((520, 724), (470, 736))):
        cv.line(p1, p2, 15, TABBY)                    # flank stripes
    cv.ellipse(356, 762, 118, 142, CREAM_FUR)         # belly
    # coffee splats that landed on the belly
    for x, y, r in ((308, 706, 17), (392, 756, 13), (336, 812, 11),
                    (414, 692, 8), (286, 776, 8)):
        cv.circle(x, y, r, COFFEE)
        cv.circle(x + r, y + r * 0.6, r * 0.45, COFFEE)
    # front feet planted at the bottom
    cv.ellipse_o(268, 906, 58, 34, ORANGE, INK, 6)
    cv.ellipse_o(448, 906, 58, 34, ORANGE, INK, 6)
    for x in (248, 288, 428, 468):
        cv.line((x, 888), (x, 910), 5, TABBY)
    cv.ellipse(268, 916, 22, 11, PINK)
    cv.ellipse(448, 916, 22, 11, PINK)

    # flattened ears, pressed sideways in alarm
    cv.poly_o([(212, 252), (44, 332), (168, 402)], ORANGE, INK, 7)
    cv.poly([(196, 286), (90, 330), (172, 372)], PINK)
    cv.poly_o([(508, 252), (666, 338), (548, 402)], ORANGE, INK, 7)
    cv.poly([(524, 286), (622, 334), (546, 372)], PINK)

    # huge head
    cv.ellipse_o(360, 392, 218, 188, ORANGE, INK, 8)
    for x in (296, 360, 424):                         # forehead stripes
        cv.line((x, 222), (x + (x - 360) // 6, 272), 16, TABBY)
    for p1, p2 in (((168, 392), (222, 404)), ((552, 392), (498, 404))):
        cv.line(p1, p2, 13, TABBY)                    # cheek stripes
    cv.ellipse(360, 492, 118, 74, CREAM_FUR)          # muzzle
    cv.ellipse(216, 478, 34, 20, (250, 190, 160))     # blush
    cv.ellipse(504, 478, 34, 20, (250, 190, 160))

    # worried raised brows, inner ends lifted
    cv.line((216, 314), (340, 266), 16, INK)
    cv.line((504, 314), (380, 266), 16, INK)

    # enormous eyes, tiny pupils darting hard toward the mug (right)
    for ex in (284, 440):
        cv.ellipse_o(ex, 386, 64, 74, WHITE, INK, 7)
        cv.circle(ex + 35, 400, 11, INK)
        cv.circle(ex + 39, 395, 4, WHITE)
        cv.arc(ex, 386, 64, 74, 200, 340, 9, INK)     # upper lid line

    # pink triangle nose + wobbly zigzag mouth
    cv.poly_o([(336, 462), (384, 462), (360, 492)], PINK_DEEP, INK, 5)
    cv.polyline([(290, 534), (316, 510), (340, 536), (364, 510),
                 (388, 536), (412, 512), (434, 530)], 8, INK)

    # whiskers
    for p1, p2 in (((252, 478), (138, 452)), ((252, 502), (142, 506)),
                   ((468, 478), (582, 452)), ((468, 502), (578, 506))):
        cv.line(p1, p2, 5, INK)


def draw_arms(cv):
    # reaching arm first, so the torso swallows its shoulder
    cv.line((470, 682), (664, 584), 76, INK)
    cv.line((470, 682), (664, 584), 62, ORANGE)
    cv.line((560, 612), (584, 646), 14, TABBY)


def draw_paws(cv):
    # left arm in front of the flank, paw raised, pad to the viewer:
    # "stop, it wasn't me"
    cv.line((218, 688), (162, 618), 70, INK)
    cv.line((218, 688), (162, 618), 56, ORANGE)
    cv.ellipse_o(146, 566, 70, 80, ORANGE, INK, 7)
    for tx, ty in ((102, 516), (140, 502), (178, 516)):
        cv.ellipse_o(tx, ty, 17, 21, PINK, INK, 4)   # toe beans
    cv.ellipse_o(146, 584, 34, 30, PINK, INK, 4)     # main pad

    # right paw hovering over the fallen mug,
    # underside wet with coffee, one long drip falling
    pts = cv.rot_ellipse(692, 572, 66, 50, -18, INK)
    cv.rot_ellipse(692, 572, 58, 42, -18, ORANGE)
    cv.rot_ellipse(700, 596, 48, 24, -18, COFFEE)    # wet underside
    for tx, ty in ((648, 548), (676, 534), (706, 532)):
        cv.circle(tx, ty, 12, ORANGE_DARK)            # knuckle bumps
    cv.line((678, 612), (678, 694), 13, COFFEE)       # long drip
    cv.drop(678, 720, 17, COFFEE, outline=None)
    cv.circle(730, 636, 8, COFFEE)


def draw_sweat_and_bubble(cv):
    # sweat drops flying off both cheeks
    for x, y, s, tilt in ((96, 420, 24, -14), (70, 500, 19, -18),
                          (118, 330, 17, -10), (612, 420, 22, 14),
                          (640, 500, 17, 18)):
        cv.drop(x, y, s, BLUE_SWEAT, tilt=tilt)
    # speech bubble, whole and clear of the edges
    tail = [(648, 222), (540, 336), (726, 226)]
    cv.poly_o(tail, WHITE, INK, 6)
    cv.rrect(584, 30, 402, 202, 44, WHITE, INK, 7)
    cv.rect(636, 196, 104, 30, WHITE)                 # hide tail seam
    cv.line((648, 222), (540, 336), 6, INK)
    cv.line((726, 226), (540, 336), 6, INK)
    draw_text(cv, "I TRIED TO", 785, 66, 6, INK)
    draw_text(cv, "CATCH IT.", 785, 140, 6.6, RED_DARK)


def render():
    cv = Canvas()
    draw_room(cv)
    draw_puddle(cv)
    draw_mug(cv)
    draw_arms(cv)
    draw_cat(cv)
    draw_paws(cv)
    draw_sweat_and_bubble(cv)
    return cv.buf


def downsample(buf):
    """Box-average the 2x render down to 1024x1024."""
    out = bytearray(1024 * 1024 * 3)
    stride = W * 3
    for y in range(1024):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            out[j] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[j + 1] = (buf[i0 + 1] + buf[i0 + 4] +
                          buf[i1 + 1] + buf[i1 + 4]) >> 2
            out[j + 2] = (buf[i0 + 2] + buf[i0 + 5] +
                          buf[i1 + 2] + buf[i1 + 5]) >> 2
    return out


def png_bytes(rgb):
    raw = bytearray()
    row = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += rgb[y * row:(y + 1) * row]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    data = png_bytes(downsample(render()))
    try:
        os.makedirs("/output", exist_ok=True)
        with open("/output/entry.png", "wb") as fh:
            fh.write(data)
    except OSError:
        with open("entry.png", "wb") as fh:
            fh.write(data)


if __name__ == "__main__":
    main()
