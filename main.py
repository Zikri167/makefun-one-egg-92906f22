import math
import os
import random
import struct
import sys
import zlib

W = 1024
H = 1024
N = W * H

rng = random.Random(20261206)


def clamp(v, a=0.0, b=1.0):
    if v < a:
        return a
    if v > b:
        return b
    return v


def smooth(a, b, x):
    t = clamp((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


def mixc(c1, c2, t):
    return (c1[0] + (c2[0] - c1[0]) * t,
            c1[1] + (c2[1] - c1[1]) * t,
            c1[2] + (c2[2] - c1[2]) * t)


# ---------- precomputed noise fields (bytearrays, 0..255) ----------
def make_grid(gw, gh):
    return [[rng.random() for _ in range(gw)] for _ in range(gh)]


def upsample(grid, gw, gh):
    xs0 = []
    xs1 = []
    xw = []
    for x in range(W):
        gx = x * gw / W
        x0 = int(gx)
        xs0.append(x0)
        xs1.append(x0 + 1 if x0 + 1 < gw else 0)
        xw.append(gx - x0)
    out = bytearray(N)
    for y in range(H):
        gy = y * gh / H
        y0 = int(gy)
        fy = gy - y0
        y1 = y0 + 1 if y0 + 1 < gh else 0
        r0 = grid[y0]
        r1 = grid[y1]
        rowv = [r0[k] * (1.0 - fy) + r1[k] * fy for k in range(gw)]
        base = y * W
        for x in range(W):
            fx = xw[x]
            out[base + x] = int((rowv[xs0[x]] * (1.0 - fx) +
                                 rowv[xs1[x]] * fx) * 255.0)
    return out


nb_mid = upsample(make_grid(90, 90), 90, 90)
nb_streak = upsample(make_grid(28, 240), 28, 240)

# organic edge-radius tables (1440 angle steps) for white and yolk
white_edge = []
yolk_edge = []
for k in range(1440):
    a = k * 0.00436332 - math.pi
    white_edge.append(1.0 + 0.10 * math.sin(3 * a + 1.3) +
                      0.07 * math.sin(5 * a + 0.5) +
                      0.045 * math.sin(8 * a + 2.1) +
                      0.03 * math.sin(13 * a + 0.7))
    yolk_edge.append(1.0 + 0.030 * math.sin(3 * a + 0.7) +
                     0.018 * math.sin(6 * a + 2.0) +
                     0.010 * math.sin(11 * a))
groove_tab = [math.exp(-((d - 468.0) ** 2) * 0.0034722) for d in range(820)]

# per-pixel random bytes from a seeded LCG (deterministic)
rb = bytearray(N)
_s = 987654321
for i in range(N):
    _s = (_s * 1103515245 + 12345) & 0x7FFFFFFF
    rb[i] = (_s >> 15) & 255


# ---------- stamp helpers ----------
def stamp_disc(buf, cx, cy, r, val, additive=False):
    x0 = max(0, int(cx - r))
    x1 = min(W - 1, int(cx + r))
    y0 = max(0, int(cy - r))
    y1 = min(H - 1, int(cy + r))
    r2 = r * r
    for yy in range(y0, y1 + 1):
        dy = yy - cy
        base = yy * W
        for xx in range(x0, x1 + 1):
            dx = xx - cx
            d2 = (dx * dx + dy * dy) / r2
            if d2 < 1.0:
                f = 1.0 - d2
                v = int(val * f * f)
                idx = base + xx
                if additive:
                    nv = buf[idx] + v
                    buf[idx] = 255 if nv > 255 else nv
                elif v > buf[idx]:
                    buf[idx] = v


def stamp_seg(buf, ax, ay, bx, by, r, val):
    steps = int(max(abs(bx - ax), abs(by - ay)) / 1.4) + 1
    for s in range(steps + 1):
        t = s / steps
        stamp_disc(buf, ax + (bx - ax) * t, ay + (by - ay) * t, r, val)


def stamp_ellipse(buf, cx, cy, rx, ry, val):
    x0 = max(0, int(cx - rx))
    x1 = min(W - 1, int(cx + rx))
    y0 = max(0, int(cy - ry))
    y1 = min(H - 1, int(cy + ry))
    for yy in range(y0, y1 + 1):
        dy = (yy - cy) / ry
        base = yy * W
        for xx in range(x0, x1 + 1):
            dx = (xx - cx) / rx
            dn = math.sqrt(dx * dx + dy * dy)
            if dn < 1.0:
                v = int(val * smooth(1.0, 0.45, dn))
                idx = base + xx
                if v > buf[idx]:
                    buf[idx] = v


def dot(buf, cx, cy, r, val):
    x0 = max(0, int(cx - r))
    x1 = min(W - 1, int(cx + r))
    y0 = max(0, int(cy - r))
    y1 = min(H - 1, int(cy + r))
    for yy in range(y0, y1 + 1):
        for xx in range(x0, x1 + 1):
            if (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r:
                buf[yy * W + xx] = val


# ---------- scene data ----------
tomatoes = []
for (tx, ty, tr) in [(128, 505, 54), (925, 425, 56), (745, 165, 47),
                     (320, 118, 42), (938, 322, 46), (102, 905, 47),
                     (760, 955, 42), (92, 148, 40)]:
    rot = rng.random() * 6.283
    pockets = []
    for k in range(4):
        a = rot + k * 1.5708 + 0.4
        pockets.append((tx + math.cos(a) * tr * 0.46,
                        ty + math.sin(a) * tr * 0.46,
                        math.cos(a), math.sin(a), tr * 0.21, tr * 0.135))
    seeds = []
    for k in range(7):
        a = rot + k * 0.8976 + 0.2
        seeds.append((tx + math.cos(a) * tr * 0.46,
                      ty + math.sin(a) * tr * 0.46,
                      tr * rng.uniform(0.038, 0.05)))
    seeds.append((tx + tr * 0.1, ty - tr * 0.08, tr * 0.04))
    seeds.append((tx - tr * 0.12, ty + tr * 0.1, tr * 0.04))
    tomatoes.append((tx, ty, tr, pockets, seeds,
                     2.0 * (tr * 0.27) ** 2, 2.0 * (tr * 0.5) ** 2))

toasts = []
for (tcx, tcy, ang, bf) in [(720, 870, -0.62, 0.97), (815, 835, -0.45, 1.0),
                            (895, 785, -0.28, 1.03)]:
    toasts.append((tcx, tcy, math.cos(ang), math.sin(ang), bf))

hash_mounds = [(212, 800, 218, 152), (302, 716, 122, 82),
               (148, 448, 148, 118), (862, 548, 168, 128)]

shred_hi = bytearray(N)
shred_lo = bytearray(N)
for (hcx, hcy, hrx, hry) in hash_mounds:
    base_ang = rng.uniform(-0.25, 0.25)
    for _ in range(340):
        while True:
            px = hcx + (rng.random() * 2 - 1) * hrx * 0.94
            py = hcy + (rng.random() * 2 - 1) * hry * 0.94
            if ((px - hcx) / hrx) ** 2 + ((py - hcy) / hry) ** 2 < 0.90:
                break
        ang = base_ang + (rng.random() - 0.5) * 0.9
        ln = rng.uniform(10, 22)
        dx = math.cos(ang) * ln * 0.5
        dy = math.sin(ang) * ln * 0.5
        stamp_seg(shred_lo, px - dx + 1.5, py - dy + 2.5,
                  px + dx + 1.5, py + dy + 2.5, 3.4, rng.randint(80, 160))
        stamp_seg(shred_hi, px - dx, py - dy, px + dx, py + dy,
                  2.8, rng.randint(110, 230))

shadow = bytearray(N)
stamp_ellipse(shadow, 548, 502, 392, 326, 95)
for (hcx, hcy, hrx, hry) in hash_mounds:
    stamp_ellipse(shadow, hcx + 17, hcy + 23, hrx * 1.02, hry * 1.02, 115)
for (tx, ty, tr, _p, _s2, _d1, _d2) in tomatoes:
    stamp_ellipse(shadow, tx + 10, ty + 14, tr * 1.06, tr * 1.06, 105)
for (tcx, tcy, _c, _s3, _bf) in toasts:
    stamp_ellipse(shadow, tcx + 15, tcy + 21, 122, 46, 115)

steam = bytearray(N)


def wisp(p0, p1, p2, r0, r1, v0, v1):
    for s in range(41):
        t = s / 40.0
        mt = 1 - t
        px = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        py = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        stamp_disc(steam, px, py, r0 + (r1 - r0) * t,
                   int(v0 + (v1 - v0) * t), additive=True)


wisp((455, 208), (415, 120), (445, 38), 10, 30, 64, 18)
wisp((545, 198), (586, 106), (554, 30), 9, 28, 58, 16)
wisp((215, 662), (184, 556), (210, 468), 9, 26, 54, 15)
wisp((512, 928), (490, 852), (516, 788), 8, 20, 42, 13)

herb = bytearray(N)


def herb_fleck(cx, cy):
    ang = rng.random() * 6.283
    ln = rng.uniform(5.0, 9.5)
    dx = math.cos(ang) * ln * 0.5
    dy = math.sin(ang) * ln * 0.5
    stamp_seg(herb, cx - dx, cy - dy, cx + dx, cy + dy, 1.6,
              rng.randint(110, 235))


for _ in range(58):
    while True:
        px = 500 + (rng.random() * 2 - 1) * 345
        py = 440 + (rng.random() * 2 - 1) * 285
        if ((px - 500) / 360) ** 2 + ((py - 440) / 300) ** 2 < 0.92:
            break
    if (px - 500) ** 2 + (py - 400) ** 2 > 215 ** 2:
        herb_fleck(px, py)
for _ in range(30):
    (hcx, hcy, hrx, hry) = hash_mounds[rng.randrange(len(hash_mounds))]
    while True:
        px = hcx + (rng.random() * 2 - 1) * hrx * 0.9
        py = hcy + (rng.random() * 2 - 1) * hry * 0.9
        if ((px - hcx) / hrx) ** 2 + ((py - hcy) / hry) ** 2 < 0.85:
            break
    herb_fleck(px, py)
for _ in range(12):
    px = rng.uniform(120, 904)
    py = rng.uniform(120, 904)
    if (px - 512) ** 2 + (py - 560) ** 2 < 600 ** 2:
        herb_fleck(px, py)
for _ in range(6):
    px = 500 + rng.uniform(60, 165)
    py = 400 + rng.uniform(40, 150)
    if (px - 500) ** 2 + (py - 400) ** 2 < 195 ** 2:
        herb_fleck(px, py)

speck = bytearray(N)
for _ in range(38):
    while True:
        px = 500 + (rng.random() * 2 - 1) * 185
        py = 400 + (rng.random() * 2 - 1) * 185
        if (px - 500) ** 2 + (py - 400) ** 2 < 185 ** 2 and \
                not (px < 462 and py < 342):
            break
    dot(speck, px, py, rng.uniform(0.9, 1.5), 1)
for _ in range(20):
    while True:
        px = 500 + (rng.random() * 2 - 1) * 180
        py = 400 + (rng.random() * 2 - 1) * 180
        if (px - 500) ** 2 + (py - 400) ** 2 < 180 ** 2:
            break
    dot(speck, px, py, rng.uniform(0.8, 1.3), 2)
for _ in range(24):
    while True:
        px = 500 + (rng.random() * 2 - 1) * 340
        py = 440 + (rng.random() * 2 - 1) * 280
        if ((px - 500) / 360) ** 2 + ((py - 440) / 300) ** 2 < 0.9 and \
                (px - 500) ** 2 + (py - 400) ** 2 > 215 ** 2:
            break
    dot(speck, px, py, rng.uniform(1.0, 1.7), 1)

river_segs = []


def add_path(pts):
    for i in range(len(pts) - 1):
        ax, ay, wa = pts[i]
        bx, by, wb = pts[i + 1]
        vx = bx - ax
        vy = by - ay
        river_segs.append((ax, ay, bx, by, wa, wb, vx, vy, vx * vx + vy * vy))


add_path([(500, 572, 78), (480, 645, 60), (505, 712, 52),
          (488, 785, 50), (512, 852, 56), (500, 922, 64), (512, 990, 76)])

# ---------- render (layered buffers, inlined math for speed) ----------
def render():
    SQ = math.sqrt
    EX = math.exp
    AT = math.atan2
    SN = math.sin
    NM = nb_mid
    NS = nb_streak
    RB = rb
    SH = shadow
    HI = shred_hi
    LO = shred_lo
    HB = herb
    SP = speck
    ST = steam
    WE = white_edge
    YE = yolk_edge
    GT = groove_tab
    VT = []
    for s in range(8192):
        dc = math.sqrt(s * 64) * 0.0013812
        t = (dc - 0.55) * 2.0
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        VT.append(1.0 - 0.13 * (t * t * (3.0 - 2.0 * t)))
    LT = [1.07 - 0.13 * (k * 0.00048828) for k in range(2049)]
    IV = 0.0039215686
    fr = [0.0] * N
    fg = [0.0] * N
    fb = [0.0] * N
    plank_shade = [0.93, 1.0, 0.97, 1.05, 0.95, 1.01]

    # ----- layer 1: wooden table + cream plate + contact shadows -----
    for y in range(H):
        yb = y * W
        pdy = y - 560
        psh = plank_shade[(y // 175) % 6]
        gap = (y % 175) < 3
        for x in range(W):
            i = yb + x
            pdx = x - 512
            pd = SQ(pdx * pdx + pdy * pdy)
            pr = pd * 0.00151515
            if pr < 0.996:
                if pd < 455.0:
                    f = 0.99 + 0.02 * (1.0 - pd * 0.0021978)
                    t = (pdx + pdy) * 0.0011 + 0.5
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    f *= 1.0 - 0.05 * t
                    r = 250.0 * f
                    g = 245.0 * f
                    b = 234.0 * f
                else:
                    t = (pd - 455.0) * 0.0142857
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    t = t * t * (3.0 - 2.0 * t)
                    r = 250.0 + 3.0 * t
                    g = 245.0 + 4.0 * t
                    b = 234.0 + 7.0 * t
                    hl = (-pdx * 0.6 - pdy * 0.8) * 0.001515 + 0.5
                    hl = 0.0 if hl < 0.0 else (1.0 if hl > 1.0 else hl)
                    t2 = (pd - 500.0) * 0.0071428
                    t2 = 0.0 if t2 < 0.0 else (1.0 if t2 > 1.0 else t2)
                    t2 = t2 * t2 * (3.0 - 2.0 * t2)
                    f = 0.93 + 0.11 * hl * t2
                    r *= f
                    g *= f
                    b *= f
                gi = int(pd)
                gv = GT[gi] if gi < 820 else 0.0
                t3 = (pd - 622.0) * 0.0263157
                t3 = 0.0 if t3 < 0.0 else (1.0 if t3 > 1.0 else t3)
                t3 = t3 * t3 * (3.0 - 2.0 * t3)
                f = (1.0 - 0.03 * gv) * (1.0 - 0.20 * t3) * \
                    (0.994 + 0.012 * NM[i] * IV)
                r *= f
                g *= f
                b *= f
            else:
                tf = psh * (0.90 + 0.18 * NS[i] * IV)
                r = 158.0 * tf
                g = 110.0 * tf
                b = 68.0 * tf
                if gap:
                    r *= 0.55
                    g *= 0.55
                    b *= 0.55
                if pr < 1.07:
                    t = (1.07 - pr) * 14.2857
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    t = t * t * (3.0 - 2.0 * t)
                    t2 = (pdx + pdy) * 0.000757 + 0.5
                    t2 = 0.0 if t2 < 0.0 else (1.0 if t2 > 1.0 else t2)
                    f = 1.0 - 0.38 * t * (0.55 + 0.45 * t2)
                    r *= f
                    g *= f
                    b *= f
                if pr < 1.004:
                    t = (1.004 - pr) * 125.0
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    t = t * t * (3.0 - 2.0 * t)
                    r += (205.0 - r) * t
                    g += (202.0 - g) * t
                    b += (195.0 - b) * t
            shv = SH[i]
            if shv:
                f = 1.0 - 0.30 * shv * IV
                r *= f
                g *= f
                b *= f
            fr[i] = r
            fg[i] = g
            fb[i] = b

    # ----- layer 2: hash brown mounds with chunky shredded texture -----
    for (hcx, hcy, hrx, hry) in hash_mounds:
        x0 = max(0, hcx - hrx - 10)
        x1 = min(W - 1, hcx + hrx + 10)
        y0 = max(0, hcy - hry - 10)
        y1 = min(H - 1, hcy + hry + 10)
        irx = 1.0 / hrx
        iry = 1.0 / hry
        shx = hcx - hrx * 0.35
        shy = hcy - hry * 0.4
        for y in range(y0, y1 + 1):
            yb = y * W
            ddy = (y - hcy) * iry
            ddy2 = ddy * ddy
            sy = y - shy
            for x in range(x0, x1 + 1):
                i = yb + x
                ddx = (x - hcx) * irx
                nbv = NM[((y >> 2) * W) + (x >> 2)] * IV
                dn = SQ(ddx * ddx + ddy2) + (nbv - 0.5) * 0.12
                if dn >= 1.03:
                    continue
                t = (1.03 - dn) * 16.6667
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                cov = t * t * (3.0 - 2.0 * t)
                tt = 0.55 + 0.34 * (-ddy) + 0.22 * (NS[i] * IV - 0.5) + \
                    0.12 * (nbv - 0.5)
                tt = 0.0 if tt < 0.0 else (1.0 if tt > 1.0 else tt)
                r = 166.0 + 48.0 * tt
                g = 102.0 + 46.0 * tt
                b = 36.0 + 24.0 * tt
                if nbv > 0.72:
                    t = (nbv - 0.72) * 1.6
                    t = 0.5 if t > 0.5 else t
                    r += (142.0 - r) * t
                    g += (86.0 - g) * t
                    b += (30.0 - b) * t
                shi = HI[i] * IV * 0.50
                r += (246.0 - r) * shi
                g += (191.0 - g) * shi
                b += (96.0 - b) * shi
                slo = LO[i] * IV * 0.38
                r += (118.0 - r) * slo
                g += (69.0 - g) * slo
                b += (21.0 - b) * slo
                nmv = NM[i]
                if nmv > 235:
                    r += (108.0 - r) * 0.6
                    g += (60.0 - g) * 0.6
                    b += (17.0 - b) * 0.6
                elif nmv < 18:
                    r += (255.0 - r) * 0.55
                    g += (227.0 - g) * 0.55
                    b += (161.0 - b) * 0.55
                t = (dn - 0.84) * 6.25
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                t = t * t * (3.0 - 2.0 * t)
                dome = -ddx * 0.5 - ddy * 0.5 + 0.5
                dome = 0.0 if dome < 0.0 else (1.0 if dome > 1.0 else dome)
                f = (1.0 - 0.22 * t) * (0.86 + 0.26 * dome) * \
                    (1.0 + 0.10 * (1.0 - dn if dn < 1.0 else 0.0))
                sx = x - shx
                f *= 1.0 + 0.16 * EX(-(sx * sx + sy * sy) * 0.00004)
                r *= f
                g *= f
                b *= f
                fr[i] += (r - fr[i]) * cov
                fg[i] += (g - fg[i]) * cov
                fb[i] += (b - fb[i]) * cov

    # ----- layer 3: halved cherry tomatoes -----
    for (tx, ty, trad, pockets, seeds, sp_den, sp_den2) in tomatoes:
        x0 = max(0, tx - trad - 4)
        x1 = min(W - 1, tx + trad + 4)
        y0 = max(0, ty - trad - 4)
        y1 = min(H - 1, ty + trad + 4)
        itr = 1.0 / trad
        for y in range(y0, y1 + 1):
            yb = y * W
            ddy = y - ty
            for x in range(x0, x1 + 1):
                ddx = x - tx
                d = SQ(ddx * ddx + ddy * ddy) * itr
                if d >= 1.03:
                    continue
                i = yb + x
                t = (1.03 - d) * 16.6667
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                cov = t * t * (3.0 - 2.0 * t)
                if d > 0.79:
                    tt = 0.5 + (-ddx * 0.6 - ddy * 0.8) * itr * 0.625
                    tt = 0.0 if tt < 0.0 else (1.0 if tt > 1.0 else tt)
                    r = 188.0 + 40.0 * tt
                    g = 31.0 + 31.0 * tt
                    b = 23.0 + 16.0 * tt
                    sx = x - (tx - trad * 0.36)
                    sy = y - (ty - trad * 0.42)
                    sp = EX(-(sx * sx + sy * sy) / sp_den) * 0.75
                    sp = 1.0 if sp > 1.0 else sp
                    r += (255.0 - r) * sp
                    g += (214.0 - g) * sp
                    b += (192.0 - b) * sp
                else:
                    t = d * 1.2658
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    t = t * t * (3.0 - 2.0 * t)
                    r = 252.0 - 16.0 * t
                    g = 152.0 - 54.0 * t
                    b = 112.0 - 38.0 * t
                    for (px, py, ca, sa, prx, pry) in pockets:
                        qx = x - px
                        qy = y - py
                        u = qx * ca + qy * sa
                        v = -qx * sa + qy * ca
                        dn = SQ((u / prx) ** 2 + (v / pry) ** 2)
                        if dn < 1.0:
                            t = (1.0 - dn) * 2.0
                            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                            t = t * t * (3.0 - 2.0 * t) * 0.85
                            r += (248.0 - r) * t
                            g += (150.0 - g) * t
                            b += (110.0 - b) * t
                            if dn < 0.45:
                                t2 = (0.45 - dn) * 0.9
                                r += (232.0 - r) * t2
                                g += (108.0 - g) * t2
                                b += (78.0 - b) * t2
                    for (sx2, sy2, sr) in seeds:
                        qx = x - sx2
                        qy = y - sy2
                        if qx * qx + qy * qy < sr * sr:
                            r = 250.0
                            g = 232.0
                            b = 185.0
                            break
                    if d < 0.17:
                        r += (251.0 - r) * 0.6
                        g += (182.0 - g) * 0.6
                        b += (142.0 - b) * 0.6
                    sx = x - (tx - trad * 0.3)
                    sy = y - (ty - trad * 0.35)
                    sp = EX(-(sx * sx + sy * sy) / sp_den2) * 0.28
                    r += (255.0 - r) * sp
                    g += (240.0 - g) * sp
                    b += (225.0 - b) * sp
                fr[i] += (r - fr[i]) * cov
                fg[i] += (g - fg[i]) * cov
                fb[i] += (b - fb[i]) * cov

    # ----- layer 4: toast soldiers with melted butter -----
    for (tcx, tcy, tcos, tsin, bf) in toasts:
        x0 = max(0, tcx - 130)
        x1 = min(W - 1, tcx + 130)
        y0 = max(0, tcy - 130)
        y1 = min(H - 1, tcy + 130)
        for y in range(y0, y1 + 1):
            yb = y * W
            ddy = y - tcy
            for x in range(x0, x1 + 1):
                ddx = x - tcx
                if ddx * ddx + ddy * ddy >= 16900:
                    continue
                u = ddx * tcos + ddy * tsin
                v = -ddx * tsin + ddy * tcos
                qx = abs(u) - 62.5
                qy = abs(v) - 13.0
                ax = qx if qx > 0 else 0.0
                ay = qy if qy > 0 else 0.0
                mq = qx if qx > qy else qy
                sdf = SQ(ax * ax + ay * ay) + (mq if mq < 0 else 0.0) - 20.0
                if sdf >= 2.5:
                    continue
                i = yb + x
                t = (2.5 - sdf) * 0.25
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                cov = t * t * (3.0 - 2.0 * t)
                nmid = NM[i] * IV
                if sdf > -8.0:
                    r = 152.0 + 36.0 * nmid
                    g = 90.0 + 32.0 * nmid
                    b = 35.0 + 18.0 * nmid
                    if nmid > 0.70:
                        t = (nmid - 0.70) * 2.2
                        t = 0.6 if t > 0.6 else t
                        r += (120.0 - r) * t
                        g += (70.0 - g) * t
                        b += (28.0 - b) * t
                else:
                    r = 238.0
                    g = 192.0
                    b = 112.0
                    if nmid > 0.58:
                        t = (nmid - 0.58) * 1.7
                        t = 1.0 if t > 1.0 else t
                        r += (196.0 - r) * t
                        g += (136.0 - g) * t
                        b += (64.0 - b) * t
                    f = 0.95 + 0.09 * nmid
                    t = (abs(u) - 40.0) * 0.0238
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    f *= 1.0 - 0.10 * (t * t * (3.0 - 2.0 * t))
                    r *= f
                    g *= f
                    b *= f
                    if NM[i] > 240:
                        r *= 0.88
                        g *= 0.88
                        b *= 0.88
                    bu = (u + 16.0) * 0.0192307
                    bv = (v + 4.0) * 0.0555556
                    bn = bu * bu + bv * bv
                    if bn < 1.0:
                        bs = SQ(bn)
                        t = (1.0 - bs) * 2.2222
                        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                        t = t * t * (3.0 - 2.0 * t) * 0.88
                        r += (255.0 - r) * t
                        g += (239.0 - g) * t
                        b += (176.0 - b) * t
                        sp = EX(-((v + 10.0) * (v + 10.0)) * 0.013888) * \
                            0.4 * t
                        r += (255.0 - r) * sp
                        g += (252.0 - g) * sp
                        b += (235.0 - b) * sp
                    du = (u - 30.0) * 0.0555556
                    dv = (v - 26.0) * 0.0833333
                    dn = du * du + dv * dv
                    if dn < 1.0:
                        t = (1.0 - SQ(dn)) * 0.8
                        r += (255.0 - r) * t
                        g += (240.0 - g) * t
                        b += (182.0 - b) * t
                t = (v + 6.0) * 0.0277778
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                t = t * t * (3.0 - 2.0 * t)
                f = (1.0 - 0.13 * t) * bf
                r *= f
                g *= f
                b *= f
                fr[i] += (r - fr[i]) * cov
                fg[i] += (g - fg[i]) * cov
                fb[i] += (b - fb[i]) * cov

    # ----- layer 5: egg white with organic edge and fine lacy rim -----
    for y in range(56, 825):
        yb = y * W
        wdy = y - 440
        ny = wdy * 0.00333333
        ny2 = ny * ny
        ydy = y - 400
        for x in range(50, 951):
            wdx = x - 500
            nx = wdx * 0.00277778
            bd = SQ(nx * nx + ny2)
            if bd >= 1.28:
                continue
            i = yb + x
            ang = AT(ny, nx)
            ai = int((ang + 3.14159265) * 229.183)
            if ai > 1439:
                ai = 1439
            d = bd / WE[ai]
            if d >= 1.03:
                continue
            t = (1.03 - d) * 22.2222
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            cov = t * t * (3.0 - 2.0 * t)
            t = (d - 0.15) * 1.17647
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t) * 0.55
            t2 = wdy * 0.0012
            t2 = 0.0 if t2 < 0.0 else (1.0 if t2 > 1.0 else t2)
            tt = t + t2 * 0.25
            tt = 1.0 if tt > 1.0 else tt
            r = 253.0 - 14.0 * tt
            g = 249.0 - 20.0 * tt
            b = 240.0 - 34.0 * tt
            sx = x - 372
            sy = y - 292
            sp = EX(-(sx * sx + sy * sy) * 0.0000222) * 0.32
            r += (255.0 - r) * sp
            g += (255.0 - g) * sp
            b += (252.0 - b) * sp
            shx = (x - 534) * 0.0044444
            shy = (y - 440) * 0.005
            shd = SQ(shx * shx + shy * shy)
            t = (1.18 - shd) * 2.1739
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t) * 0.30
            r += (226.0 - r) * t
            g += (213.0 - g) * t
            b += (188.0 - b) * t
            yd = SQ(wdx * wdx + ydy * ydy) * 0.00480769
            if yd < 1.32:
                t = (1.32 - yd) * 3.3333
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                t = t * t * (3.0 - 2.0 * t) * 0.45
                r += (252.0 - r) * t
                g += (238.0 - g) * t
                b += (196.0 - b) * t
            nmid = NM[i] * IV
            if d > 0.70 and nmid > 0.90:
                r += (252.0 - r) * 0.35
                g += (244.0 - g) * 0.35
                b += (226.0 - b) * 0.35
            t = (d - 0.84) * 6.25
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            lt = t * t * (3.0 - 2.0 * t)
            tt = lt * 0.25
            r += (224.0 - r) * tt
            g += (172.0 - g) * tt
            b += (96.0 - b) * tt
            t = (nmid - 0.55) * 4.0
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t)
            tt = lt * t * 0.50
            r += (205.0 - r) * tt
            g += (145.0 - g) * tt
            b += (72.0 - b) * tt
            f = 0.99 + 0.02 * nmid
            r *= f
            g *= f
            b *= f
            fr[i] += (r - fr[i]) * cov
            fg[i] += (g - fg[i]) * cov
            fb[i] += (b - fb[i]) * cov

    # ----- layer 6: wide glossy river of yolk, irregular pool, droplets -----
    droplets = [(428, 902, 30, 17), (602, 932, 34, 19), (556, 858, 20, 12),
                (615, 960, 75, 36), (380, 812, 30, 13), (330, 845, 20, 10),
                (500, 614, 98, 28)]
    for y in range(545, H):
        yb = y * W
        off_sin = SN(y * 0.021)
        for x in range(265, 775):
            best = 1e9
            bsd = 0.0
            bw = 45.0
            for (ax, ay, bx, by, wa, wb, vx, vy, l2) in river_segs:
                wx = x - ax
                wy = y - ay
                t = (wx * vx + wy * vy) / l2
                if t < 0.0:
                    t = 0.0
                elif t > 1.0:
                    t = 1.0
                ddx = x - (ax + vx * t)
                ddy = y - (ay + vy * t)
                w = wa + (wb - wa) * t
                lim = best + w
                d2 = ddx * ddx + ddy * ddy
                if d2 < lim * lim:
                    dist = SQ(d2)
                    fld = dist - w
                    if fld < best:
                        best = fld
                        bw = w
                        bsd = dist if (vx * wy - vy * wx) >= 0 else -dist
            i = yb + x
            nmid = NM[i] * IV
            ex = (x - 512) * 0.0052632
            pey = (y - 978) * 0.0117647
            ed = SQ(ex * ex + pey * pey) + (nmid - 0.5) * 0.10
            pf = (ed - 1.0) * 85.0
            pool_won = False
            if pf < best:
                best = pf
                bw = 85.0
                bsd = (x - 512) * 0.35
                pool_won = True
            for (dcx, dcy, drx, dry) in droplets:
                ex = (x - dcx) / drx
                ey = (y - dcy) / dry
                ed = SQ(ex * ex + ey * ey)
                pf = (ed - 1.0) * dry
                if pf < best:
                    best = pf
                    bw = dry * 1.6
                    bsd = (x - dcx) * 0.4
            if best >= 2.5:
                continue
            t = (2.5 - best) * 0.2222
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            cov = t * t * (3.0 - 2.0 * t)
            u = -best / (bw * 0.92)
            u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
            t = u * 1.81818
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t)
            r = 222.0 + 33.0 * t
            g = 102.0 + 74.0 * t
            b = 10.0 + 34.0 * t
            tt = 0.30 * (1.0 - u)
            r += (248.0 - r) * tt
            g += (142.0 - g) * tt
            b += (20.0 - b) * tt
            flow = NS[x * W + y] * IV
            off = (0.42 + 0.14 * off_sin) * bw
            q = (bsd - off) / (0.27 * bw)
            t = (u - 0.04) * 2.7778
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t)
            fs = (flow - 0.35) * 2.8571
            fs = 0.0 if fs < 0.0 else (1.0 if fs > 1.0 else fs)
            fs = fs * fs * (3.0 - 2.0 * fs)
            hl = EX(-q * q) * t * (0.25 + 0.45 * fs)
            hl = 1.0 if hl > 1.0 else hl
            r += (255.0 - r) * hl
            g += (242.0 - g) * hl
            b += (196.0 - b) * hl
            t = u * 7.6923
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t)
            f = (0.80 + 0.20 * t) * (0.95 + 0.08 * flow)
            if bsd < 0.0:
                t = (-bsd / bw - 0.1) * 1.25
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                f *= 1.0 - 0.18 * (t * t * (3.0 - 2.0 * t))
            if pool_won and pey < 0.0:
                t = -pey
                t = 1.0 if t > 1.0 else t
                f *= 1.0 + 0.12 * (1.0 - u) * t
            if RB[i] > 253:
                f *= 1.10
            r *= f
            g *= f
            b *= f
            fr[i] += (r - fr[i]) * cov
            fg[i] += (g - fg[i]) * cov
            fb[i] += (b - fb[i]) * cov

    # ----- layer 7: giant glossy yolk dome, slightly organic -----
    for y in range(180, 621):
        yb = y * W
        ydy = y - 400
        ny = ydy * 0.00510204
        ny2 = ny * ny
        for x in range(268, 733):
            ydx = x - 500
            nx = ydx * 0.00480769
            bd = SQ(nx * nx + ny2)
            if bd >= 1.10:
                continue
            ang = AT(ny, nx)
            ai = int((ang + 3.14159265) * 229.183)
            if ai > 1439:
                ai = 1439
            d = bd / YE[ai]
            if d >= 1.04:
                continue
            i = yb + x
            t = (1.04 - d) * 22.2222
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            cov = t * t * (3.0 - 2.0 * t)
            h = SQ(1.0 - d * d) if d < 1.0 else 0.0
            ld = (-ydx * 0.55 - ydy * 0.83) * 0.00480769
            tt = 0.30 + 0.42 * h + 0.30 * ld + 0.10 * (1.0 - d)
            tt = 0.0 if tt < 0.0 else (1.0 if tt > 1.0 else tt)
            r = 224.0 + 31.0 * tt
            g = 100.0 + 87.0 * tt
            b = 7.0 + 46.0 * tt
            tt = 0.28 * (1.0 - abs(d - 0.55))
            r += (248.0 - r) * tt
            g += (140.0 - g) * tt
            b += (17.0 - b) * tt
            gx = x - 500
            gy = y - 596
            gg = EX(-(gx * gx + gy * gy) * 0.000102) * 0.65
            r += (255.0 - r) * gg
            g += (178.0 - g) * gg
            b += (42.0 - b) * gg
            sx = x - 424
            sy = y - 310
            sp = EX(-(sx * sx + sy * sy) * 0.0001486) * 0.82
            sp = 1.0 if sp > 1.0 else sp
            r += (255.0 - r) * sp
            g += (248.0 - g) * sp
            b += (220.0 - b) * sp
            sx = x - 414
            sy = y - 298
            sp = EX(-(sx * sx + sy * sy) * 0.001953) * 0.9
            sp = 1.0 if sp > 1.0 else sp
            r += (255.0 - r) * sp
            g += (255.0 - g) * sp
            b += (250.0 - b) * sp
            sx = x - 605
            sy = y - 525
            sp = EX(-(sx * sx + sy * sy) * 0.0000617) * 0.16
            r += (255.0 - r) * sp
            g += (205.0 - g) * sp
            b += (120.0 - b) * sp
            t = (d - 0.82) * 5.5556
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            t = t * t * (3.0 - 2.0 * t)
            f = (1.0 - 0.23 * t) * \
                (0.96 + 0.07 * NM[((y >> 2) * W) + (x >> 2)] * IV)
            r *= f
            g *= f
            b *= f
            fr[i] += (r - fr[i]) * cov
            fg[i] += (g - fg[i]) * cov
            fb[i] += (b - fb[i]) * cov

    # ----- layer 8: herbs, seasoning, steam, warm morning grade -----
    out = bytearray(N * 3)
    for y in range(H):
        yb = y * W
        dcy = y - 512
        dcy2 = dcy * dcy
        for x in range(W):
            i = yb + x
            r = fr[i]
            g = fg[i]
            b = fb[i]
            hv = HB[i]
            if hv:
                t = hv * IV
                tt = t * 1.2
                tt = 1.0 if tt > 1.0 else tt
                r += (30.0 + 40.0 * t - r) * tt
                g += (95.0 + 55.0 * t - g) * tt
                b += (40.0 + 22.0 * t - b) * tt
            spv = SP[i]
            if spv == 1:
                r += (32.0 - r) * 0.82
                g += (26.0 - g) * 0.82
                b += (20.0 - b) * 0.82
            elif spv == 2:
                r += (255.0 - r) * 0.85
                g += (255.0 - g) * 0.85
                b += (255.0 - b) * 0.85
            stv = ST[i]
            if stv:
                a = stv * IV * 0.6
                r += (255.0 - r) * a
                g += (252.0 - g) * a
                b += (247.0 - b) * a
            gray = 0.299 * r + 0.587 * g + 0.114 * b
            r = gray + (r - gray) * 1.09
            g = gray + (g - gray) * 1.09
            b = gray + (b - gray) * 1.09
            dcx = x - 512
            vi = (dcx * dcx + dcy2) >> 6
            if vi > 8191:
                vi = 8191
            f = LT[x + y] * VT[vi]
            grain = (RB[(i * 13) % N] - 128) * 0.005
            o = i * 3
            v = int(r * f + grain)
            out[o] = (0 if v < 0 else (255 if v > 255 else v)) & 254
            v = int(g * f + grain)
            out[o + 1] = (0 if v < 0 else (255 if v > 255 else v)) & 254
            v = int(b * f + grain)
            out[o + 2] = (0 if v < 0 else (255 if v > 255 else v)) & 254
    return out


rgb = render()


# ---------- PNG writer (zlib + struct, Paeth filter) ----------
def write_png(path, pixels):
    stride = W * 3
    raw = bytearray()
    prev = bytes(stride)
    for yy in range(H):
        row = pixels[yy * stride:(yy + 1) * stride]
        fr = bytearray(stride)
        for k in range(3):
            fr[k] = (row[k] - prev[k]) & 255
        for k in range(3, stride):
            a = row[k - 3]
            b = prev[k]
            c = prev[k - 3]
            p = a + b - c
            pa = p - a
            if pa < 0:
                pa = -pa
            pb = p - b
            if pb < 0:
                pb = -pb
            pc = p - c
            if pc < 0:
                pc = -pc
            if pa <= pb and pa <= pc:
                pr = a
            elif pb <= pc:
                pr = b
            else:
                pr = c
            fr[k] = (row[k] - pr) & 255
        raw.append(4)
        raw += fr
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
    if len(sys.argv) > 1:
        out = sys.argv[1]
    elif os.path.isdir("/output"):
        out = "/output/entry.png"
    else:
        out = "entry.png"
    size = write_png(out, rgb)
    print("wrote", out, size)


if __name__ == "__main__":
    main()
