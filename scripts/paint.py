"""Portable graphics and true perspective court projection. Coordinates in metres."""

from __future__ import annotations

import math

import cv2 as cv
import numpy as np
from local_media import cache, check, font
from PIL import Image, ImageDraw

CIT = "D8FD51"
PEARL = "F3F8F5"
PALE = "B9CDDD"
FAINT = "8BA9BD"
BG = "071524"
DARK = "081A27"
GOLD = "FFD679"
SKY = "74D3FF"
VIO = "BAA0FF"
TURQ = "49E6CB"
RED = "FF9963"
PINK = "EB9AFB"
PALETTE = [GOLD, TURQ, "FFAE79", VIO, SKY, "FF8C9B", "EAB974", "92EBBD", "A0A3FA", "57DAF7"]
AA = cv.LINE_AA


def col(hexadecimal):
    return (
        tuple(bytes.fromhex(hexadecimal.lstrip("#"))[::-1])
        if isinstance(hexadecimal, str)
        else tuple(map(int, hexadecimal))
    )


def sat(x):
    return float(min(1, max(x, 0)))


def smooth(x):
    x = sat(x)
    return x * x * (3 - 2 * x)


def wh(vertical):
    return (1080, 1920) if vertical else (1920, 1080)


def pt(x, y):
    return round(float(x)), round(float(y))


def line(im, a, b, c, n=1):
    cv.line(im, pt(*a), pt(*b), col(c), int(n), AA)


def box(im, x, y, w, h, c):
    cv.rectangle(im, pt(x, y), pt(x + w - 1, y + h - 1), col(c), -1)


def dot(im, p, r, c, outline=-1):
    cv.circle(im, pt(*p), round(r), col(c), outline, AA)


def polygon(im, pts, c):
    cv.fillConvexPoly(im, np.int32(np.rint(pts)), col(c), AA)


def tilt(im, x, y, w, h, c, skew=9):
    polygon(im, [(x + skew, y), (x + w + skew, y), (x + w, y + h), (x, y + h)], c)


def rect(im, x, y, w, h, c, strength):
    q = im[round(y) : round(y + h), round(x) : round(x + w)]
    if q.size:
        cv.addWeighted(q, 1 - strength, np.full_like(q, col(c)), strength, 0, q)


def paste(im, top, x, y, alpha=1.0):
    x, y = pt(x, y)
    a = max(0, -x)
    b = max(0, -y)
    j = min(top.shape[1], im.shape[1] - x)
    k = min(top.shape[0], im.shape[0] - y)
    if a >= j or b >= k:
        return
    top = top[b:k, a:j]
    dest = im[y + b : y + k, x + a : x + j]
    if top.shape[2] == 4:
        w = top[:, :, 3:] * np.float32(alpha / 255.0)
        dest[:] = top[:, :, :3] * w + dest * (1.0 - w)
    elif alpha >= 1:
        dest[:] = top
    else:
        cv.addWeighted(dest, 1.0 - alpha, top, alpha, 0.0, dest)


@cache(600)
def lettering(s, h, color, latin=False, slant=0.0, limit=None, metal=False):
    f = font(round(h * 1.14), latin)
    ox, oy, right, bottom = f.getbbox(s)
    m = Image.new("L", (max(1, right - ox + 6), max(1, bottom - oy + 6)))
    ImageDraw.Draw(m).text((3 - ox, 3 - oy), s, font=f, fill=255)
    m = m.crop(m.getbbox()) if m.getbbox() else m
    w = max(1, round(m.width * h / max(1, m.height)))
    if limit:
        w = min(w, max(1, round(limit - h * slant)))
    a = cv.resize(np.array(m), (w, h), interpolation=cv.INTER_LANCZOS4)
    if slant:
        a = cv.warpAffine(
            a,
            np.float32([[1, -slant, h * slant], [0, 1, 0]]),
            (w + math.ceil(h * slant), h),
            flags=cv.INTER_CUBIC,
        )
    ih, iw = a.shape
    out = np.empty((ih, iw, 4), np.uint8)
    out[:, :, 3] = a
    if metal:
        yy = np.linspace(0, 1, ih)[:, None, None]
        light = np.interp(yy, [0, 0.19, 0.5, 0.54, 0.73, 1], [1, 0.6, 0.35, 0.68, 0.44, 0.69])
        base = np.float32(col(color))
        v = base * (0.55 + light * 0.57) + np.exp(-np.square((yy - 0.255) * 7)) * 51
        dist = cv.distanceTransform((a > 127).astype(np.uint8), cv.DIST_L2, 3)[:, :, None]
        v = v + np.exp(-dist / 2.5) * 75
        out[:, :, :3] = np.clip(v, 0, 255)
    else:
        out[:, :, :3] = col(color)
    return out


def text(
    im, x, y, s, h=27, c=PEARL, align="l", limit=None, latin=None, slant=0, metal=False, alpha=1.0
):
    s = str(s).strip()
    if not s:
        return 0
    if s in ("—", "–", "-"):
        size = round(min(limit or h, h * 0.92))
        thick = max(2, round(h * 0.105))
        xx = x - {"l": 0, "r": 1, "c": 0.5}[align] * size
        box(im, xx, y - thick * 0.48, size, thick, c)
        return size
    if latin is None:
        latin = s.isascii()
    obj = lettering(s, int(h), c, latin, slant, limit, metal)
    w = obj.shape[1]
    x = x - w * {"l": 0, "r": 1, "c": 0.5}[align]
    paste(im, obj, x, y - h * 0.5, alpha)
    return w


def lines(im, x, y, s, h, maxwidth, count=2, c=PEARL, lead=None):
    s = s.strip()
    rows = []
    for part in s.splitlines():
        current = ""
        for ch in part:
            test = current + ch
            if len(current) > 0 and font(h).getlength(test) > maxwidth * 0.95:
                rows.append(current)
                current = ch
            else:
                current = test
        if current:
            rows.append(current)
    if len(rows) > count:
        rows[count - 1] = rows[count - 1][:-1] + "…"
    for k, row in enumerate(rows[:count]):
        text(im, x, y + (lead or h * 1.58) * k, row, h, c, limit=maxwidth)
    return min(count, len(rows))


@cache(9)
def fabric(w, h, c=SKY):
    x = np.arange(w // 4 + 1, dtype="f")[None, :] / (w / 4)
    y = np.arange(h // 4 + 1, dtype="f")[:, None] / (h / 4)
    z = 0.19 * np.exp(-((x - 0.81) ** 2 * 4.4 + (y - 0.34) ** 2 * 8.6)) + 0.078 * np.exp(
        -((x - 0.1) ** 2 * 6 + (y - 0.91) ** 2 * 9)
    )
    u = x + 0.21 * y
    z += (
        0.032 * np.exp(-(((u - 0.92) * 11) ** 2))
        + 0.055 * np.exp(-(((u - 0.891) * 167) ** 2))
        + 0.033 * np.exp(-(((u - 0.235) * 50) ** 2))
    )
    a = np.float32(col(BG)) + z[:, :, None] * np.float32(col(c))
    img = cv.resize(np.clip(a, 0, 255).astype("uint8"), (w, h), interpolation=cv.INTER_CUBIC)
    for i in range(-h, w, 51):
        line(img, (i, h), (i + round(0.21 * h), 0), "0F2939")
    return img


def fit(img, w, h, c=BG):
    ih, iw = img.shape[:2]
    k = min(w / iw, h / ih)
    a = cv.resize(
        img,
        (max(1, round(iw * k)), max(1, round(ih * k))),
        interpolation=cv.INTER_AREA if k < 1 else cv.INTER_LINEAR,
    )
    out = np.full((h, w, 3), col(c), np.uint8)
    paste(out, a, (w - a.shape[1]) / 2, (h - a.shape[0]) / 2)
    return out


def ball(im, x, y, r):
    r = int(r)
    dot(im, (x, y), r, CIT)
    for d in (-1, 1):
        p = []
        for t in np.linspace(-1.0, 1.0, 26):
            a = d * (0.37 + 0.245 * t * t)
            b = t * 0.8
            p.append(pt(x + r * (0.866 * a - 0.5 * b), y + r * (0.5 * a + 0.866 * b)))
        cv.polylines(im, [np.int32(p)], False, col(DARK), max(1, round(r * 0.113)), AA)


def mark(im, x, y, n, sc=1.0):
    ball(im, x + 21 * sc, y, 20 * sc)
    text(im, x + 58 * sc, y, "TENNIS", round(29 * sc), PEARL, slant=0.12)
    text(im, x + 192 * sc, y, f"/ TOP {n:02d}", round(25 * sc), CIT, slant=0.12)


def shine(im, x, y, r, c):
    x, y = pt(x, y)
    r = int(r)
    l = max(x - r, 0)
    b = max(y - r, 0)
    w = min(im.shape[1], x + r)
    h = min(im.shape[0], y + r)
    if w <= l or h <= b:
        return
    a = np.arange(l, w)[None] - x
    v = np.arange(b, h)[:, None] - y
    glow = np.exp((-4.0 / r**2) * (a * a + v * v))[:, :, None]
    im[b:h, l:w] = np.minimum(255, im[b:h, l:w] + np.float32(col(c)) * 0.57 * glow)


def project(data, az, el, w, h):
    a, e = math.radians(az), math.radians(el)
    si, co, se, ce = math.sin(a), math.cos(a), math.sin(e), math.cos(e)
    mat = np.array([[co, -si, 0], [-si * se, -co * se, -ce], [si * ce, co * ce, -se]])

    def lens(points):
        q = (np.asarray(points) - [0, 11.885, 0]) @ mat.T
        return q[:, :2] * (64.0 / (64.0 + q[:, 2:]))

    corners = lens([[x, y, z] for x in (-7.15, 7.15) for y in (-2.82, 26.59) for z in (-0.87, 1.3)])
    factor = min(w * 0.968 / np.ptp(corners[:, 0]), h * 0.954 / np.ptp(corners[:, 1]))
    mid = (corners.max(0) + corners.min(0)) * 0.5
    return (lens(data) - mid) * factor + [w / 2, h / 2]


@cache(26)
def court_tile(w, h, angle, sky, ground):
    # Camera, surface, net and routes share one pinhole projection.
    el = 35 if angle else 90

    def pos(*args):
        return project(args, angle, el, w, h)

    bg = fabric(w, h, SKY).copy()
    a0 = np.float32(col(ground))
    for z, col0 in [
        (-0.72, "081323"),
        (-0.64, "33526A"),
        (-0.37, "142C43"),
        (-0.15, sky),
        (0, "123F50"),
    ]:
        polygon(bg, pos((-7, -2.62, z), (7, -2.62, z), (7, 26.39, z), (-7, 26.39, z)), col0)

    def field(x, y, xx, yy, c):
        polygon(bg, pos((x, y, 0), (xx, y, 0), (xx, yy, 0), (x, yy, 0)), c)

    field(-5.485, 0, 5.485, 23.77, a0 * 0.74)
    for i in range(10):
        field(-4.115, 23.77 * i / 10, 4.115, 23.77 * (i + 1) / 10, a0 * (0.92 if i % 2 else 0.96))
    field(-4.115, 5.485, 4.115, 18.285, a0 * 1.05)
    for y, wide in ((0, 5.485), (23.77, 5.485), (5.485, 4.115), (18.285, 4.115)):
        line(bg, *pos((-wide, y, 0), (wide, y, 0)), "CCDFEC", 2 if h > 535 else 1)
    for x in (-5.485, -4.115, 0, 4.115, 5.485):
        line(
            bg,
            *pos((x, 0 if x else 5.485, 0), (x, 23.77 if x else 18.285, 0)),
            "C7D7E4",
            2 if h > 535 else 1,
        )
    for y in (0, 23.77):
        line(bg, *pos((0, y, 0), (0, y + (0.23 if not y else -0.23), 0)), PEARL, 2)
    for y in np.arange(-2, 26):
        for x in (-6.89, 6.89):
            line(bg, *pos((x, y, 0), (0.976 * x, y, 0)), "6393A1", 1)
    if angle:
        polygon(
            bg,
            pos((-6.18, 11.885, 0), (6.18, 11.885, 0), (6.18, 11.885, 1.07), (-6.18, 11.885, 1.07)),
            "091720",
        )
        for x in np.linspace(-6.14, 6.14, 42):
            line(bg, *pos((x, 11.885, 0), (x, 11.885, 0.91)), "2C4957")
        for x in (-6.18, 6.18):
            line(bg, *pos((x, 11.885, 0), (x, 11.885, 1.11)), PEARL, 2)
        for x in (-6.18, 6.18):
            line(bg, *pos((0, 11.885, 0.914), (x, 11.885, 1.07)), PEARL, 2)
    else:
        line(bg, *pos((-6.16, 11.885, 0), (6.16, 11.885, 0)), PEARL, 2)
    return bg


def mapcolors(cfg, row):
    teams = row["teams"]
    stars = cfg["stars"]
    order = [s for t in teams for s in t]
    if stars and stars[0] in teams[1]:
        order = teams[1] + teams[0]
    order = stars + [u for u in order if u not in stars]
    defaults = [CIT, TURQ, RED, PINK] if len(order) > 2 else [CIT, RED]
    custom = cfg.get("colors", {})
    known = {n: custom[n].lstrip("#").upper() for n in order if n in custom}
    check(
        len(set(known.values())) == len(known),
        "Two players in the same point have the same supplied color",
    )
    pool = defaults + [SKY, VIO, GOLD, "FFDFFB", "9CFFC3"]
    for i, player in enumerate(order):
        if player not in known:
            known[player] = next(c for c in pool[i:] + pool[:i] if c not in known.values())
    return known


def ink(s, colors, r):
    if s.get("player") in colors:
        return colors[s["player"]]
    if s.get("team") in (1, 2) and len(r["teams"][s["team"] - 1]) == 1:
        return colors[r["teams"][s["team"] - 1][0]]
    return PALE


def actor(s):
    return s.get("player") or (f"第 {s['team']} 方" if s.get("team") else "未辨")


def pose(keys, t):
    # Never carry a hidden player beyond the observed track.
    a = np.asarray(keys)
    if not len(a) or t < a[0, 0] - 0.05 or t > a[-1, 0] + 0.1:
        return
    j = np.searchsorted(a[:, 0], t)
    if j > 0 and j < len(a) and a[j, 0] - a[j - 1, 0] > 0.90:
        return
    return np.array([np.interp(t, a[:, 0], a[:, i]) for i in [1, 2]]), len(a[0]) > 3 and a[
        min(j, len(a) - 1), 3
    ] > 0.3


def path_points(s):
    if s.get("xyz"):
        return np.asarray(s["xyz"]), True
    start = s.get("hit")
    end = s.get("land") or s.get("to")
    if not start or not end:
        return None, False
    return np.linspace([*start, 0.04], [*end, 0.04], 27), False


def route(r, colors, t, w, h, ang=38, picks=None, base=None, all_land=True):
    # Ground-only routes are dashed. No generic parabolas masquerade as measured arcs.
    color = PALETTE[r["rank"] - 1]
    field = r.get("surface", "hard")
    surface = {"clay": "AB6049", "grass": "367C62", "purple": "534C95", "hard": "265A92"}.get(
        field, "265A92"
    )
    im = court_tile(w, h, ang, color, surface).copy() if base is None else base.copy()
    el = 35 if ang else 90

    def xy(x):
        return project(x, ang, el, w, h)

    shots = r.get("shots") or []
    active = [(i, s) for i, s in enumerate(shots, 1) if s["t"] <= t + 0.0001]
    if picks is None:
        selected = active[-2:]
    else:
        selected = [(i, s) for i, s in active if i in picks]
    if all_land or picks is not None:
        wants = active if picks is None else selected
        spots = [(i, s) for i, s in wants if s.get("land") and t >= s["end"] - 0.00001]
        if spots:
            pp0 = xy([[*s["land"], 0.04] for i, s in spots])
            for (i, s), p in zip(spots, pp0):
                c = ink(s, colors, r)
                radius = 6 if w > 390 else 5
                dot(im, p, radius + 2, DARK)
                dot(im, p, radius, c, 2 if s.get("result") == "estimated" else -1)
                if i == active[-1][0]:
                    dot(im, p, radius + 6, c, 2)
    for i, s in selected:
        points, full = path_points(s)
        if points is None or "end" not in s:
            continue
        fraction = sat((t - s["t"]) / (s["end"] - s["t"]))
        if picks is None and (
            i != active[-1][0]
            and t > active[-1][1]["t"] + 0.26
            or i == active[-1][0]
            and t > s["end"] + 0.45
        ):
            continue
        if not ang:
            points = points.copy()
            points[:, 2] = 0
        u = np.linspace(0, 1, len(points))
        left = points[u < fraction]
        tip = np.array([np.interp(fraction, u, col0) for col0 in points.T])
        p = xy(np.vstack([left, tip]))
        c = ink(s, colors, r)
        th = 3 if w >= 500 else 2
        if i != active[-1][0] and picks is None:
            c = np.float32(col(c)) * 0.52
        if full:
            cv.polylines(
                im, [np.int32(p.round())], False, col(np.float32(col(c)) * 0.55), th + 2, AA
            )
            cv.polylines(im, [np.int32(p.round())], False, col(c), th, AA)
        else:
            for a, b in list(zip(p, p[1:]))[::2]:
                line(im, a, b, c, th)
        if fraction < 1 and i == active[-1][0]:
            shine(im, *p[-1], 18, c)
            dot(im, p[-1], 6, c)
            dot(im, p[-1], 3, PEARL)
        if picks is not None and w > 480:
            dot(im, p[0], 16, DARK)
            dot(im, p[0], 14, c)
            text(im, p[0][0], p[0][1], i, 15, DARK, "c", 26)
    if picks is None and r.get("tracks"):
        for name, keys in r["tracks"].items():
            now = pose(keys, t)
            if now is None or name not in colors:
                continue
            c = colors[name]
            pos, dim = now
            if dim:
                c = np.float32(col(c)) * 0.74
            travel = [pose(keys, t - 0.10 * k) for k in range(7)]
            points = [[*q[0], 0.04] for q in travel if q is not None]
            path = xy(points)
            for i, (a, b) in enumerate(zip(path, path[1:])):
                line(im, a, b, np.float32(col(c)) * (0.76 - 0.06 * i), max(1, 5 - i))
            p = path[0]
            size = 9 if w >= 450 else 6
            dot(im, p, size + 4, DARK)
            dot(im, p, size + 2, c, 2)
            dot(im, p, size - 1, c)
            if ang and w >= 450:
                q = xy([[*pos, 1.35]])[0]
                line(im, p, q, DARK, 10)
                line(im, p, q, c, 6)
                dot(im, q, 7, DARK)
                dot(im, q, 5, c)
    return im
