#!/usr/bin/env python3
"""Sunrise Souffle - one egg, one legendary breakfast.

Procedural software renderer, stdlib only. Draws a fluffy golden
souffle omelette with a glossy jammy yolk over crispy hash potatoes,
roasted cherry tomatoes and herbs on a dark rustic plate.
Deterministic: fixed seed, no clocks, no network.
"""

import math
import os
import random
import struct
import zlib

W = 1024
H = 1024
SEED = 92906

# ---------------------------------------------------------------- colors
TABLE_TOP = (74, 50, 30)
TABLE_BOT = (34, 21, 13)
PLATE_OUT = (46, 41, 38)
PLATE_RIM = (96, 84, 72)
PLATE_IN = (63, 55, 49)
PLATE_IN_D = (40, 35, 32)
HASH_L = (240, 188, 96)
HASH_M = (214, 148, 66)
HASH_D = (150, 92, 36)
HASH_X = (112, 62, 24)
OME_L = (252, 212, 122)
OME_M = (240, 170, 70)
OME_D = (198, 114, 34)
OME_X = (146, 76, 26)
CREAM = (252, 236, 186)
YOLK_L = (255, 190, 52)
YOLK_M = (248, 140, 20)
YOLK_D = (214, 92, 6)
TOM_L = (255, 122, 88)
TOM_M = (218, 52, 38)
TOM_D = (138, 24, 18)
HERB_L = (96, 186, 92)
HERB_D = (40, 116, 52)
CAPTION = (236, 214, 170)

rng = random.Random(SEED)
buf = bytearray(W * H * 3)


# ---------------------------------------------------------------- helpers
def clamp(v):
    return 0 if v < 0 else (255 if v > 255 else int(v))


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return (lerp(c1[0], c2[0], t), lerp(c1[1], c2[1], t), lerp(c1[2], c2[2], t))


def smoothstep(a, b, x):
    t = (x - a) / (b - a)
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return t * t * (3.0 - 2.0 * t)


def blend_px(x, y, r, g, b, a):
    if a <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
        return
    i = (y * W + x) * 3
    if a >= 1.0:
        buf[i] = clamp(r)
        buf[i + 1] = clamp(g)
        buf[i + 2] = clamp(b)
    else:
        ia = 1.0 - a
        buf[i] = clamp(buf[i] * ia + r * a)
        buf[i + 1] = clamp(buf[i + 1] * ia + g * a)
        buf[i + 2] = clamp(buf[i + 2] * ia + b * a)


def add_px(x, y, r, g, b, a):
    if a <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
        return
    i = (y * W + x) * 3
    buf[i] = clamp(buf[i] + r * a)
    buf[i + 1] = clamp(buf[i + 1] + g * a)
    buf[i + 2] = clamp(buf[i + 2] + b * a)


def ellipse(cx, cy, rx, ry, c_mid, c_edge, c_hi=None, hi_at=(-0.35, -0.4),
            alpha=1.0, feather=1.6, light=0.35):
    """Filled ellipse with radial gradient + directional light."""
    x0 = max(0, int(cx - rx - 2))
    x1 = min(W - 1, int(cx + rx + 2))
    y0 = max(0, int(cy - ry - 2))
    y1 = min(H - 1, int(cy + ry + 2))
    inv_rx = 1.0 / rx
    inv_ry = 1.0 / ry
    for y in range(y0, y1 + 1):
        v = (y - cy) * inv_ry
        row = y * W * 3
        for x in range(x0, x1 + 1):
            u = (x - cx) * inv_rx
            d2 = u * u + v * v
            if d2 > 1.06:
                continue
            d = math.sqrt(d2)
            a = alpha * (1.0 - smoothstep(1.0 - feather / max(rx, ry), 1.0, d))
            if a <= 0.003:
                continue
            t = d * d
            r = lerp(c_mid[0], c_edge[0], t)
            g = lerp(c_mid[1], c_edge[1], t)
            b = lerp(c_mid[2], c_edge[2], t)
            lit = (-u * 0.55 - v * 0.75) * light
            r += lit * 60.0
            g += lit * 52.0
            b += lit * 38.0
            if c_hi is not None:
                hu = u - hi_at[0]
                hv = v - hi_at[1]
                hd = math.sqrt(hu * hu + hv * hv)
                hs = max(0.0, 1.0 - hd * 1.9)
                hs = hs * hs
                r = lerp(r, c_hi[0], hs * 0.75)
                g = lerp(g, c_hi[1], hs * 0.75)
                b = lerp(b, c_hi[2], hs * 0.75)
            i = row + x * 3
            ia = 1.0 - a
            buf[i] = clamp(buf[i] * ia + r * a)
            buf[i + 1] = clamp(buf[i + 1] * ia + g * a)
            buf[i + 2] = clamp(buf[i + 2] * ia + b * a)


def soft_disc(cx, cy, rad, color, alpha):
    """Very soft radial disc (for shadows, glow, steam stamps)."""
    x0 = max(0, int(cx - rad))
    x1 = min(W - 1, int(cx + rad))
    y0 = max(0, int(cy - rad))
    y1 = min(H - 1, int(cy + rad))
    inv = 1.0 / rad
    for y in range(y0, y1 + 1):
        dy = (y - cy) * inv
        row = y * W * 3
        for x in range(x0, x1 + 1):
            dx = (x - cx) * inv
            d2 = dx * dx + dy * dy
            if d2 >= 1.0:
                continue
            a = alpha * (1.0 - d2) * (1.0 - d2)
            i = row + x * 3
            ia = 1.0 - a
            buf[i] = clamp(buf[i] * ia + color[0] * a)
            buf[i + 1] = clamp(buf[i + 1] * ia + color[1] * a)
            buf[i + 2] = clamp(buf[i + 2] * ia + color[2] * a)


def blob(cx, cy, rx, ry, bumps, c_mid, c_edge, c_hi, alpha=1.0):
    """Organic blob: radius modulated by a few sine bumps."""
    x0 = max(0, int(cx - rx * 1.25))
    x1 = min(W - 1, int(cx + rx * 1.25))
    y0 = max(0, int(cy - ry * 1.25))
    y1 = min(H - 1, int(cy + ry * 1.25))
    for y in range(y0, y1 + 1):
        v = (y - cy) / ry
        row = y * W * 3
        for x in range(x0, x1 + 1):
            u = (x - cx) / rx
            d = math.sqrt(u * u + v * v)
            if d > 1.3:
                continue
            ang = math.atan2(v, u)
            rmod = 1.0
            for (freq, amp, ph) in bumps:
                rmod += amp * math.sin(freq * ang + ph)
            dn = d / rmod
            if dn > 1.02:
                continue
            a = alpha * (1.0 - smoothstep(0.985, 1.0, dn))
            if a <= 0.003:
                continue
            t = dn * dn
            r = lerp(c_mid[0], c_edge[0], t)
            g = lerp(c_mid[1], c_edge[1], t)
            b = lerp(c_mid[2], c_edge[2], t)
            lit = (-u * 0.5 - v * 0.85)
            r += lit * 34.0
            g += lit * 28.0
            b += lit * 18.0
            hu = u + 0.30
            hv = v + 0.42
            hd = math.sqrt(hu * hu + hv * hv)
            hs = max(0.0, 1.0 - hd * 1.35)
            hs = hs * hs * 0.55
            r = lerp(r, c_hi[0], hs)
            g = lerp(g, c_hi[1], hs)
            b = lerp(b, c_hi[2], hs)
            i = row + x * 3
            ia = 1.0 - a
            buf[i] = clamp(buf[i] * ia + r * a)
            buf[i + 1] = clamp(buf[i + 1] * ia + g * a)
            buf[i + 2] = clamp(buf[i + 2] * ia + b * a)


def strand(cx, cy, ln, wd, ang, c_mid, c_edge):
    """Smooth capsule strand (shredded potato) with cylindrical shading."""
    ca = math.cos(ang)
    sa = math.sin(ang)
    half = ln * 0.5
    reach = half + wd + 2
    x0 = max(0, int(cx - reach))
    x1 = min(W - 1, int(cx + reach))
    y0 = max(0, int(cy - reach))
    y1 = min(H - 1, int(cy + reach))
    for y in range(y0, y1 + 1):
        row = y * W * 3
        for x in range(x0, x1 + 1):
            dx = x - cx
            dy = (y - cy) / 0.62
            du = dx * ca + dy * sa
            dv = -dx * sa + dy * ca
            if abs(du) > half + wd or abs(dv) > wd + 1:
                continue
            over = max(0.0, abs(du) - half)
            d = math.sqrt(over * over + dv * dv) / wd
            if d > 1.02:
                continue
            a = 1.0 - smoothstep(0.92, 1.0, d)
            if a <= 0.003:
                continue
            across = dv / wd
            t = across * across
            r = lerp(c_mid[0], c_edge[0], t)
            g = lerp(c_mid[1], c_edge[1], t)
            b = lerp(c_mid[2], c_edge[2], t)
            hi = max(0.0, 1.0 - abs(across + 0.35) * 2.4)
            hi = hi * hi * 0.5
            r = lerp(r, 255, hi)
            g = lerp(g, 232, hi)
            b = lerp(b, 164, hi)
            shade = -across * 14.0
            r += shade
            g += shade * 0.85
            b += shade * 0.6
            i = row + x * 3
            ia = 1.0 - a
            buf[i] = clamp(buf[i] * ia + r * a)
            buf[i + 1] = clamp(buf[i + 1] * ia + g * a)
            buf[i + 2] = clamp(buf[i + 2] * ia + b * a)


# ---------------------------------------------------------------- scene
def draw_table():
    for y in range(H):
        t = y / (H - 1)
        base = mix(TABLE_TOP, TABLE_BOT, t)
        plank = (y // 176) % 2
        seam = 1.0 - smoothstep(0.0, 3.0, min(y % 176, 176 - (y % 176)))
        row = y * W * 3
        for x in range(W):
            grain = math.sin(x * 0.011 + math.sin(y * 0.05) * 2.2 + plank * 1.7) * 5.0
            grain += math.sin(x * 0.0021 + y * 0.013) * 4.0
            shade = grain - seam * 16.0 + plank * 4.0
            i = row + x * 3
            buf[i] = clamp(base[0] + shade)
            buf[i + 1] = clamp(base[1] + shade * 0.8)
            buf[i + 2] = clamp(base[2] + shade * 0.55)


def draw_glow_and_vignette():
    gx, gy = 190.0, 120.0
    for y in range(H):
        v = (y - 512) / 512.0
        row = y * W * 3
        for x in range(W):
            u = (x - 512) / 512.0
            dg = math.sqrt((x - gx) ** 2 + (y - gy) ** 2) / 980.0
            glow = max(0.0, 1.0 - dg)
            glow = glow * glow * 0.30
            vig = 1.0 - 0.42 * smoothstep(0.55, 1.45, math.sqrt(u * u + v * v))
            i = row + x * 3
            buf[i] = clamp(buf[i] * vig + 255 * glow * 0.55)
            buf[i + 1] = clamp(buf[i + 1] * vig + 205 * glow * 0.5)
            buf[i + 2] = clamp(buf[i + 2] * vig + 130 * glow * 0.42)


def draw_plate():
    # drop shadow
    ellipse(528, 592, 402, 322, (12, 8, 5), (12, 8, 5), alpha=0.55, feather=26)
    # outer body
    ellipse(512, 548, 398, 318, PLATE_RIM, PLATE_OUT, c_hi=(150, 134, 112),
            hi_at=(-0.45, -0.55), light=0.5)
    # inner well
    ellipse(512, 548, 332, 258, PLATE_IN, PLATE_IN_D, c_hi=(120, 106, 90),
            hi_at=(-0.4, -0.5), light=0.4)
    # inner ceramic ring: thin warm highlight separating well from rim
    for k in range(900):
        ang = k / 900.0 * math.tau
        x = 512 + math.cos(ang) * 340
        y = 548 + math.sin(ang) * 266
        lit = 0.5 + 0.5 * math.cos(ang + 2.2)
        soft_disc(x, y, 3.2, (172, 152, 124), 0.05 + 0.09 * lit)
    # rim highlight arc (top-left)
    for k in range(90):
        ang = math.radians(150 + k * 1.1)
        x = 512 + math.cos(ang) * 382
        y = 548 + math.sin(ang) * 303
        soft_disc(x, y, 9, (196, 176, 148), 0.20)
    # speckles on rim
    for _ in range(260):
        ang = rng.uniform(0, math.tau)
        rr = rng.uniform(0.86, 0.99)
        x = int(512 + math.cos(ang) * 398 * rr)
        y = int(548 + math.sin(ang) * 318 * rr)
        c = (150, 136, 116) if rng.random() < 0.5 else (28, 24, 21)
        blend_px(x, y, c[0], c[1], c[2], 0.5)


def draw_hash():
    cx, cy, rx, ry = 512, 588, 308, 196
    # base mound mass (fried gold close to strand tone, so gaps fuse)
    ellipse(cx, cy + 8, rx, ry, (208, 144, 66), (142, 86, 34), alpha=1.0, light=0.3)
    # crispy shreds: a dense fused mat of strands + cubes
    pieces = []
    for _ in range(780):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = cx + math.cos(ang) * rx * rr * 0.98
        y = cy + math.sin(ang) * ry * rr * 0.96
        pieces.append((y, x))
    pieces.sort()
    for (y, x) in pieces:
        tone = rng.random()
        mid = mix((240, 180, 86), (198, 126, 50), tone)
        edge = mix((152, 90, 34), HASH_X, rng.random() * 0.85)
        if rng.random() < 0.68:
            # shredded strand: smooth capsule at a random angle
            ang = rng.uniform(-0.9, 0.9) + (0.0 if rng.random() < 0.6 else 1.2)
            ln = rng.uniform(20, 38)
            wd = rng.uniform(6.0, 9.0)
            strand(x, y, ln, wd, ang, mid, edge)
        else:
            # small crispy potato cube
            wdt = rng.uniform(12, 20)
            ellipse(x + 2, y + 3, wdt, wdt * 0.72, (96, 54, 20), (70, 38, 14),
                    alpha=0.55, light=0.0)
            ellipse(x, y, wdt, wdt * 0.72, mid, edge, c_hi=(255, 228, 158),
                    hi_at=(-0.3, -0.5), light=0.5)
    # fusing golden wash so the shreds read as one crispy hash cake
    ellipse(cx, cy, rx * 0.99, ry * 0.97, (234, 170, 78), (172, 106, 42),
            alpha=0.15, light=0.25)
    # glistening oil sheen patches
    for _ in range(14):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random()) * 0.85
        x = cx + math.cos(ang) * rx * rr
        y = cy + math.sin(ang) * ry * rr
        ellipse(x, y, rng.uniform(14, 30), rng.uniform(5, 9), (255, 236, 180),
                (240, 200, 120), alpha=0.20, light=0.0)
    # extra dark crispy bits + salt sparkle
    for _ in range(90):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = int(cx + math.cos(ang) * rx * rr)
        y = int(cy + math.sin(ang) * ry * rr)
        blend_px(x, y, HASH_X[0], HASH_X[1], HASH_X[2], 0.75)
        blend_px(x + 1, y, HASH_X[0], HASH_X[1], HASH_X[2], 0.5)
    for _ in range(70):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = int(cx + math.cos(ang) * rx * rr)
        y = int(cy + math.sin(ang) * ry * rr)
        blend_px(x, y, 255, 246, 220, 0.85)


def draw_omelette():
    cx, cy = 512, 498
    # contact shadow on hash
    ellipse(cx + 6, cy + 128, 262, 74, (70, 40, 14), (70, 40, 14), alpha=0.5, feather=22)
    bumps = [(3, 0.045, 0.7), (5, 0.03, 2.1), (2, 0.035, 4.0)]
    blob(cx, cy, 258, 168, bumps, OME_M, OME_D, OME_L)
    # souffle puff lobes: soft, well-blended swells along the top
    for (lx, ly, lr) in [(398, 428, 82), (496, 408, 96), (602, 420, 84), (674, 456, 62)]:
        ellipse(lx, ly, lr, lr * 0.7, (250, 204, 112), OME_M, c_hi=(255, 234, 166),
                hi_at=(-0.3, -0.5), alpha=0.5, light=0.45, feather=14)
    # fine curd texture: many tiny soft bumps
    for _ in range(120):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random()) * 0.92
        x = cx + math.cos(ang) * 248 * rr
        y = cy + math.sin(ang) * 158 * rr
        r = rng.uniform(5, 13)
        c = (252, 214, 130) if rng.random() < 0.6 else (226, 152, 62)
        ellipse(x, y, r, r * 0.65, c, OME_M, alpha=0.16, light=0.2, feather=6)
    # light golden-brown toasted patches (few, soft, shallow)
    for _ in range(10):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random()) * 0.8
        x = cx + math.cos(ang) * 240 * rr
        y = cy + math.sin(ang) * 150 * rr
        r = rng.uniform(10, 26)
        ellipse(x, y, r, r * 0.6, (196, 120, 44), OME_D, alpha=rng.uniform(0.12, 0.22),
                light=0.1, feather=10)
    # butter gloss sheen streaks
    for (sx, sy, sw) in [(430, 452, 70), (560, 438, 56), (500, 560, 84), (640, 500, 44)]:
        ellipse(sx, sy, sw, 9, (255, 244, 200), (250, 220, 150), alpha=0.22, light=0.0)
    # fold crease: soft broken curve across lower third
    for k in range(170):
        t = k / 169.0
        x = 512 + (t - 0.5) * 436
        y = 596 - math.sin(t * math.pi) * 34 + math.sin(t * 9.0) * 3.0
        wob = 0.5 + 0.5 * math.sin(t * math.pi)
        soft_disc(x, y, 6, (146, 80, 28), 0.22 * wob)
        soft_disc(x, y - 9, 6, (255, 222, 144), 0.14 * wob)
    # creamy interior: warm, irregular, softly blended
    blob(512, 514, 118, 48, [(3, 0.10, 0.4), (5, 0.06, 2.0)], (250, 230, 170),
         (238, 198, 116), (255, 246, 216), alpha=0.92)
    # jammy yolk: big molten pool spilling from the slit
    blob(512, 512, 94, 48, [(3, 0.09, 1.2), (4, 0.06, 3.0), (2, 0.05, 5.1)],
         YOLK_M, YOLK_D, YOLK_L)
    # one broad molten cascade spilling into a glossy pool on the hash
    blob(492, 550, 27, 36, [(2, 0.10, 1.0)], YOLK_M, YOLK_D, YOLK_L)
    blob(496, 580, 22, 18, [(2, 0.10, 2.2)], YOLK_M, YOLK_D, YOLK_L)
    blob(505, 590, 64, 17, [(3, 0.12, 0.8)], YOLK_M, YOLK_D, YOLK_L)
    ellipse(484, 552, 4, 18, (255, 250, 235), (255, 240, 200), alpha=0.42, light=0.0)
    # one small hanging drop beside it
    blob(550, 546, 10, 15, [(2, 0.10, 0.6)], YOLK_M, YOLK_D, YOLK_L)
    # specular highlights on yolk (gloss)
    ellipse(476, 494, 22, 8, (255, 252, 240), (255, 240, 200), alpha=0.95, light=0.0)
    ellipse(530, 505, 10, 4, (255, 252, 240), (255, 240, 200), alpha=0.8, light=0.0)
    ellipse(480, 540, 5, 9, (255, 250, 235), (255, 240, 200), alpha=0.85, light=0.0)
    ellipse(500, 588, 12, 4, (255, 250, 235), (255, 240, 200), alpha=0.8, light=0.0)


def draw_hash_front():
    """A fringe of hash strands overlapping the omelette's front edge,
    so the egg sits IN the potatoes rather than on a hard line."""
    for _ in range(30):
        t = rng.random()
        x = 300 + t * 424
        y = 654 - math.sin(t * math.pi) * 12 + rng.gauss(0, 6)
        tone = rng.random()
        mid = mix((248, 200, 108), (208, 140, 58), tone)
        edge = mix((170, 104, 40), HASH_X, rng.random() * 0.8)
        ang = rng.uniform(-0.7, 0.7)
        ln = rng.uniform(22, 40)
        wd = rng.uniform(4.8, 7.0)
        strand(x, y, ln, wd, ang, mid, edge)


def draw_tomato(x, y, r):
    ellipse(x + 3, y + r * 0.55, r * 0.95, r * 0.4, (60, 30, 12), (60, 30, 12),
            alpha=0.45, feather=10)
    ellipse(x, y, r, r * 0.92, TOM_M, TOM_D, c_hi=TOM_L, hi_at=(-0.32, -0.38), light=0.55)
    # char blister
    ellipse(x + r * 0.3, y + r * 0.25, r * 0.22, r * 0.16, (90, 30, 20), TOM_D,
            alpha=0.55, light=0.0)
    # specular dot
    ellipse(x - r * 0.34, y - r * 0.36, r * 0.2, r * 0.13, (255, 250, 242),
            (255, 220, 200), alpha=0.95, light=0.0)
    # stem
    for k in range(5):
        ang = -math.pi / 2 + (k - 2) * 0.55
        sx = x + math.cos(ang) * r * 0.22
        sy = y - r * 0.82 + math.sin(ang) * r * 0.12
        ellipse(sx, sy, r * 0.16, r * 0.07, HERB_L, HERB_D, alpha=0.95, light=0.3)
    blend_px(int(x), int(y - r * 0.86), 46, 110, 50, 1.0)


def draw_tomatoes():
    draw_tomato(292, 618, 44)
    draw_tomato(722, 606, 47)
    draw_tomato(648, 672, 40)
    draw_tomato(366, 678, 38)
    draw_tomato(748, 512, 34)
    draw_tomato(268, 522, 32)


def draw_herbs():
    # clustered chive / parsley flecks (denser near yolk edge + tomatoes)
    clusters = [(512, 470), (430, 540), (600, 545), (330, 600), (690, 590),
                (470, 630), (580, 635), (512, 420)]
    for (ccx, ccy) in clusters:
        for _ in range(13):
            x = ccx + rng.gauss(0, 50)
            y = ccy + rng.gauss(0, 27)
            c = HERB_L if rng.random() < 0.55 else HERB_D
            if rng.random() < 0.5:
                ellipse(x, y, rng.uniform(4, 8), rng.uniform(2, 3.4), c, HERB_D,
                        alpha=0.95, light=0.25)
            else:
                for s in range(5):
                    blend_px(int(x + s), int(y + (s % 2)), c[0], c[1], c[2], 0.9)
    # a few larger parsley leaves beside the tomatoes
    for (lx, ly) in [(336, 566), (686, 556), (410, 646), (616, 640)]:
        for k in range(3):
            ang = rng.uniform(0, math.tau)
            ellipse(lx + math.cos(ang) * 6, ly + math.sin(ang) * 3.5, 7, 4,
                    (76, 152, 76), HERB_D, alpha=0.95, light=0.3)
    # black pepper
    for _ in range(110):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = int(512 + math.cos(ang) * 255 * rr)
        y = int(505 + math.sin(ang) * 165 * rr)
        blend_px(x, y, 30, 22, 16, 0.85)


def draw_steam():
    wisps = [(428, 0.0), (512, 2.2), (598, 4.1)]
    for (x0, ph) in wisps:
        for k in range(46):
            t = k / 45.0
            y = 392 - t * 268
            x = x0 + math.sin(t * 5.2 + ph) * (10 + t * 26)
            rad = 13 + t * 30
            a = 0.10 * (1.0 - t * 0.55) * math.sin(min(1.0, t * 3.0) * math.pi * 0.5)
            soft_disc(x, y, rad, (250, 246, 238), a)
            soft_disc(x - rad * 0.3, y, rad * 0.55, (255, 252, 246), a * 0.7)


# ---------------------------------------------------------------- caption
FONT = {
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    " ": ["00000"] * 7,
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
}


def draw_caption(text, cy=952, scale=3, tracking=4):
    widths = []
    for ch in text:
        widths.append(5 * scale + tracking)
    total = sum(widths) - tracking
    x = (W - total) // 2
    for ch in text:
        glyph = FONT.get(ch, FONT[" "])
        for gy in range(7):
            for gx in range(5):
                if glyph[gy][gx] == "1":
                    for dy in range(scale):
                        for dx in range(scale):
                            blend_px(x + gx * scale + dx, cy + gy * scale + dy,
                                     CAPTION[0], CAPTION[1], CAPTION[2], 0.92)
        x += 5 * scale + tracking
    # thin rules either side
    mid_y = cy + 3 * scale
    for rx in range((W - total) // 2 - 90, (W - total) // 2 - 22):
        blend_px(rx, mid_y, CAPTION[0], CAPTION[1], CAPTION[2], 0.55)
    for rx in range((W + total) // 2 + 22, (W + total) // 2 + 90):
        blend_px(rx, mid_y, CAPTION[0], CAPTION[1], CAPTION[2], 0.55)


# ---------------------------------------------------------------- png out
def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def write_png(path):
    raw = bytearray()
    stride = W * 3
    prev = bytes(stride)
    for y in range(H):
        row = bytes(buf[y * stride:(y + 1) * stride])
        best = None
        best_score = None
        for ftype in (1, 2, 4):
            out = bytearray(stride)
            score = 0
            if ftype == 1:
                for i in range(stride):
                    left = row[i - 3] if i >= 3 else 0
                    v = (row[i] - left) & 0xFF
                    out[i] = v
                    score += v if v < 128 else 256 - v
            elif ftype == 2:
                for i in range(stride):
                    v = (row[i] - prev[i]) & 0xFF
                    out[i] = v
                    score += v if v < 128 else 256 - v
            else:
                for i in range(stride):
                    a = row[i - 3] if i >= 3 else 0
                    b = prev[i]
                    c = prev[i - 3] if i >= 3 else 0
                    v = (row[i] - _paeth(a, b, c)) & 0xFF
                    out[i] = v
                    score += v if v < 128 else 256 - v
            if best_score is None or score < best_score:
                best_score = score
                best = (ftype, bytes(out))
        raw.append(best[0])
        raw.extend(best[1])
        prev = row
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    draw_table()
    draw_plate()
    draw_hash()
    draw_omelette()
    draw_hash_front()
    draw_tomatoes()
    draw_herbs()
    draw_steam()
    draw_glow_and_vignette()
    draw_caption("ONE EGG . LEGENDARY")
    out = "/output/entry.png" if os.path.isdir("/output") else "./entry.png"
    parent = os.path.dirname(out)
    if parent:
        os.makedirs(parent, exist_ok=True)
    size = write_png(out)
    print("wrote %s (%d bytes)" % (out, size))


if __name__ == "__main__":
    main()
