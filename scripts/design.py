"""Responsive broadcast layout for horizontal / portrait cuts. No identity in this module."""

from __future__ import annotations

import math

import cv2 as cv
import numpy as np
from local_media import viewbox
from paint import (
    BG,
    CIT,
    GOLD,
    PALE,
    PALETTE,
    PEARL,
    SKY,
    TURQ,
    actor,
    box,
    col,
    dot,
    fabric,
    fit,
    ink,
    line,
    lines,
    mapcolors,
    mark,
    paste,
    pt,
    rect,
    route,
    sat,
    shine,
    smooth,
    text,
    tilt,
    wh,
)


def number(n):
    return f"{n:02d}"


def full(cfg):
    return cfg.get("mode", "full") == "full"


def clean(cfg):
    return cfg.get("mode") == "clean"


def title(cfg):
    return cfg.get("title") or ("网球" + {5: "五佳球", 10: "十佳球"}.get(cfg["count"], "精选"))


def match(r):
    return ("    " + (r.get("score") or "vs") + "    ").join(" / ".join(u) for u in r["teams"])


def site(r):
    return "   /   ".join(filter(None, [r.get("date"), r.get("venue")]))


def hero(r):
    return next((s for j, s in enumerate(r.get("shots", []), 1) if j == r.get("key_number")), None)


def keys(r):
    if r.get("features"):
        return r["features"]
    n = len(r.get("shots", []))
    j = r.get("key_number")
    if not n:
        return []
    start = max(1, min(n - 2, (j or n) - 1))
    return list(range(start, min(n, start + 2) + 1))


def has3(r):
    return any(s.get("xyz") for s in r.get("shots", []))


def has_xy(r):
    return bool(r.get("tracks")) or any(
        s.get("land") or s.get("xyz") or (s.get("hit") and s.get("to")) for s in r.get("shots", [])
    )


def info(r):
    return "双打" if len(r["teams"][0]) == 2 else "单打"


def court_label(r):
    t = (
        "三维球路"
        if has3(r)
        else "落点示意"
        if any(s.get("land") for s in r.get("shots", []))
        else "路线示意"
    )
    if r.get("tracks"):
        t = (
            t + "与跑位"
            if any(s.get("land") or s.get("xyz") or s.get("to") for s in r.get("shots", []))
            else "跑位示意"
        )
    return t + "   /   单机位估算"


def shotnum(r):
    return str(len(r["shots"])) + " 拍" if r.get("shots") else ""


def vlabel(r):
    return "   /   ".join(filter(None, [info(r), shotnum(r), r.get("venue")]))


def counts(cfg):
    total = sum(len(r.get("shots", [])) for r in cfg["items"])
    n = len({r["venue"] for r in cfg["items"] if r.get("venue")})
    text0 = str(cfg["count"]) + " 个回合"
    if n >= 2:
        text0 += "    /    " + str(n) + " 座球场"
    if total and all(d.get("shots") for d in cfg["items"]) and not clean(cfg):
        text0 += "    /    " + str(total) + " 拍"
    return text0


def color_of(r):
    return PALETTE[r["rank"] - 1]


def bar(a, x, y, w, r, n, small=False):
    for i in range(n):
        xx = x + i * w / n
        c = color_of(r) if n - i == r["rank"] else "395269"
        tilt(a, xx, y, w / n - 10, 6 if small else 9, c, 5)
        if not small:
            text(
                a,
                xx + w / (2 * n) - 4,
                y + 41,
                number(n - i),
                22,
                c if c != "395269" else PALE,
                "c",
            )


def sideboard(a, r, colors, x0, x1, y, sz, show_score=True):
    score = r.get("score") if show_score else ""
    center = (x0 + x1) / 2
    for side in range(2):
        names = r["teams"][side]
        width = center - x0 - (136 if score else 71) - 20
        each = width / len(names)
        start = x0 if not side else x1 - width
        for k, name in enumerate(names):
            x = start + each * k
            dot(a, (x + 7, y), 7, colors[name])
            text(a, x + 27, y, name, sz, PEARL, limit=each - 41)
    text(
        a,
        center,
        y,
        score or "VS",
        sz + 7 if score else sz,
        CIT if score else PALE,
        "c",
        244 if score else 85,
        True,
    )


def cropstrip(img, w, h):
    return fit(img, w, h)


def cover(cfg, pics, w, h, t=0):
    v = h > w
    n = cfg["count"]
    rows = cfg["items"]
    champ = rows[-1]
    sel = next((r for r in reversed(rows) if has3(r)), None) or next(
        (r for r in reversed(rows) if has_xy(r)), champ
    )
    b = fabric(w, h, SKY).copy()
    canmap = full(cfg) and has_xy(sel)
    left = round(0.052 * w)
    top = round(h * (0.054 if v else 0.076))
    mark(b, left, top, n, w / 1080 if v else h / 1080)
    text(
        b,
        w - left,
        top,
        cfg.get("period") or "RALLY SELECTION",
        round(min(w, h) * 0.029),
        PALE,
        "r",
        w * 0.45,
    )
    line(b, (left, top + round(h * 0.049)), (w - left, top + round(h * 0.049)), "34576A", 2)
    if v:
        small = w / h > 0.68
        label_y = 0.203 if small else 0.21
        text(
            b,
            w / 2,
            int(h * label_y),
            "TOP " + number(n),
            round(h * (0.118 if small else 0.139)),
            GOLD,
            "c",
            w * 0.89,
            True,
            0.10,
            True,
        )
        text(b, w / 2, h * 0.351, title(cfg), round(0.069 * h), CIT, "c", w * 0.914, slant=0.075)
        box0 = (int(w * 0.898), round(h * 0.296), round(w * 0.051), round(h * 0.413))
        text(b, w / 2, h * 0.757, counts(cfg), round(h * 0.023), PEARL, "c", w * 0.9)
        py = round(0.809 * h)
        ph = round(0.107 * h)
    else:
        text(
            b,
            left - 14,
            h * 0.308,
            "TOP " + number(n),
            round(h * 0.207),
            GOLD,
            "l",
            w * 0.42,
            True,
            0.105,
            True,
        )
        text(
            b, left - 11, h * 0.518, title(cfg), round(h * 0.106), CIT, "l", w * 0.421, slant=0.095
        )
        text(b, left, h * 0.665, counts(cfg), round(0.033 * h), PEARL, "l", w * 0.418)
        box0 = (round(w * 0.482), round(h * 0.523), round(w * 0.483), round(h * 0.181))
        py = round(0.759 * h)
        ph = round(0.157 * h)
    ww, hh, xx, yy = box0
    if canmap:
        game = route(sel, mapcolors(cfg, sel), sel["end"] - sel["start"], ww, hh, 36, keys(sel))
    else:
        game = fit(pics[sel["id"]], ww, hh)
    paste(b, game, xx, yy)
    box(b, xx, yy, round((0.20 + 0.70 * smooth(t / 1.6)) * ww), 3, GOLD)
    if canmap:
        text(
            b,
            xx + 14,
            yy + min(31, h * 0.027),
            court_label(sel),
            round(min(w, h) * 0.018),
            PALE,
            limit=ww * 0.91,
        )
    pool = []
    venues = set()
    for r in rows:
        key = r.get("venue") or r["id"]
        if key in venues:
            continue
        venues.add(key)
        pool.append(r)
    if len(pool) > 4:
        pool = pool[:3] + [pool[-1]]
    if len(pool) == 1 and len(rows) > 1:
        pool = rows[: min(4, len(rows))]
    gap = round(0.009 * w)
    width = (w - left * 2 + gap) // len(pool) - gap
    for j, r in enumerate(pool):
        x = left + j * (width + gap)
        img = cropstrip(pics[r["id"]], width, ph)
        rise = int(9 * smooth(t / 1.5))
        paste(b, img, x, py - rise)
        rect(b, x, py + ph - round(ph * 0.33) - rise, width, round(ph * 0.33), BG, 0.72)
        box(b, x, py - rise, width, 4, color_of(r))
        text(
            b,
            x + 10,
            py + ph - round(ph * 0.165) - rise,
            r.get("venue") or r["title"],
            round(min(w, h) * 0.021),
            PEARL,
            limit=width - 20,
        )
    text(
        b,
        left,
        h * 0.957,
        "TENNIS    /    " + number(n) + " RALLIES",
        round(min(w, h) * 0.019),
        PALE,
    )
    text(
        b,
        w - left,
        h * 0.957,
        "原速实拍   /   逐拍复盘"
        if full(cfg) and any(r.get("shots") for r in rows)
        else "精彩回合",
        round(min(w, h) * 0.019),
        PALE,
        "r",
        w * 0.47,
    )
    return b


def padfits(a, w, h, top=0):
    return fit(a, w, h)


def gate(cfg, r, pic, v, t):
    n = cfg["count"]
    w, h = wh(v)
    color = color_of(r)
    b = fabric(w, h, color).copy()
    reveal = smooth(t / 0.31)
    phase = 1.0 - reveal
    width, height = (1080, 608) if v else (1112, 626)
    x = 0 if v else 743
    y = 638 if v else 186
    paste(b, fit(pic, width, height), x + round(84 * phase), y, 0.9)
    box(b, x, y, round(width * reveal), 4, color)
    mark(b, 64 if v else 88, 83, n)
    text(b, w - (64 if v else 88), 82, r.get("date") or "RALLY RANKING", 30, PEARL, "r", w * 0.48)
    xx, yy = (w / 2, 376) if v else (366, 436)
    text(
        b,
        xx - round(phase * w * 0.42),
        yy,
        number(r["rank"]),
        round((376 if v else 430) * (1 + t * 0.055)),
        color,
        "c",
        843 if v else 621,
        True,
        0.12,
        True,
    )
    gleam = xx - 454 + t * 1084
    shine(b, gleam, yy + 147, 84, color)
    if v:
        text(b, 62, 1342, info(r) + ("    /    " + shotnum(r) if shotnum(r) else ""), 35, color)
        text(b, 55, 1474, r["title"], 104, PEARL, limit=957, slant=0.095)
        text(b, 62, 1608, match(r), 41, PEARL, limit=950)
        text(b, 62, 1687, r.get("venue") or "", 35, PALE, limit=958)
        bar(b, 67, 1796, 946, r, n)
    else:
        text(b, 76, 762, r["title"], 82, PEARL, limit=624, slant=0.096)
        text(b, 79, 878, vlabel(r), 31, color, limit=641)
        text(b, 1847, 875, match(r), 38, PEARL, "r", 1050)
        bar(b, 80, 969, 1760, r, n)
    return b


def swipe(a, b, t, c):
    if t >= 1 or a is None:
        return b
    if t <= 0:
        return a
    h, w = a.shape[:2]
    q = (smooth(t) * 1.23 - 0.005) * w
    dst = a.copy()
    x = np.arange(h)[:, None] / h
    mx = np.clip((q - x * w * 0.206).astype(int), 0, w)
    stop = int(mx.min())
    end = int(mx.max())
    dst[:, :stop] = b[:, :stop]
    if end > stop:
        np.copyto(
            dst[:, stop:end], b[:, stop:end], where=(np.arange(stop, end)[None, :] < mx)[:, :, None]
        )
    line(dst, (q, 0), (q - 0.206 * w, h), c, 9)
    line(dst, (q + 12, 0), (q - 0.206 * w + 12, h), PEARL, 2)
    return dst


def live_stats(s, prev):
    speed = "≈" + str(s["speed"]) if s and s.get("speed") else "—"
    height = (
        ("≈{:.1f}".format(s["gap"]))
        if s and s.get("gap") is not None
        else "下网"
        if s and s.get("result") == "net"
        else "—"
    )
    between = "%.2f" % (s["t"] - prev["t"]) if s and prev else "—"
    return [("水平均速", speed, "km/h"), ("过网净高", height, "米"), ("击球间隔", between, "秒")]


def numbers(b, l, y, w, values, sz=60):
    for j, (label, value, unit) in enumerate(values):
        x = l + w * j / 3
        if j:
            line(b, (x - 24, y - 6), (x - 24, y + sz + 42), "39566B", 2)
        text(b, x, y, label, round(sz * 0.46), PALE, limit=w / 3 - 46)
        size = text(
            b, x, y + sz + 16, value, round(sz * 0.94), CIT if not j else PEARL, limit=w / 3 - 91
        )
        if value not in ("—", "下网"):
            text(b, x + size + 12, y + sz * 1.35, unit, round(sz * 0.4), PALE, limit=70)


def verdict(r):
    if r.get("winner"):
        return " / ".join(r["teams"][r["winner"] - 1]) + " 得分    ·    " + r["finish"]
    return r["finish"]


def waveform(b, x, y, w, clip, shots, colors, r, duration):
    if clip is None or not len(clip):
        return
    p = np.max(np.abs(clip), axis=1)
    n = min(int(w / 3), len(p))
    p = p[: n * (len(p) // n)].reshape(n, -1).max(1)
    p = np.minimum(1, p / (np.percentile(p, 98) + 0.0001))
    for j, t in enumerate(p):
        a = x + j * w / n
        line(b, (a, y - 2 - t * 29), (a, y + 2 + t * 29), "7CABC0", 2)
    for s in shots:
        dot(b, (x + w * s["t"] / duration, y - 44), 5, ink(s, colors, r))


def trail(img, s, t, cal, where):
    if not s or not cal or not s.get("pixels") or t > s.get("end", 0) + 0.03:
        return
    pts = np.array(s["pixels"])
    recent = pts[(pts[:, 0] <= t + 0.0001) & (pts[:, 0] > t - 0.15)]
    if len(recent) < 2:
        return
    x, y, w, h = where
    pw, ph = cal["size"]
    scale = min(w / pw, h / ph)
    px = recent[:, 1:] * scale + [x + (w - scale * pw) / 2, y + (h - scale * ph) / 2]
    for i, (p, q) in enumerate(zip(px, px[1:])):
        if np.linalg.norm(q - p) > w * 0.15 or recent[i + 1, 0] - recent[i, 0] > 0.065:
            continue
        aa = np.minimum(p, q).astype(int) - 6
        bb = np.maximum(p, q).astype(int) + 6
        if min(aa) < 0 or bb[0] >= img.shape[1] or bb[1] >= img.shape[0]:
            continue
        crop = img[aa[1] : bb[1], aa[0] : bb[0]]
        overlay = crop.copy()
        line(overlay, p - aa, q - aa, CIT, 2)
        cv.addWeighted(overlay, 0.42, crop, 0.58, 0.0, crop)


class Live:
    def __init__(self, cfg, r, v, clip=None):
        self.cfg = cfg
        self.r = r
        self.v = v
        self.colors = mapcolors(cfg, r)
        self.ss = r.get("shots", []) if full(cfg) else []
        self.dur = r["end"] - r["start"]
        c = color_of(r)
        n = cfg["count"]
        a = fabric(*wh(v), c).copy()
        self.frame = (0, 248, 1080, 608) if v else (26, 104, 1552, 874)
        if clean(cfg):
            self.frame = (0, 0, *wh(v))
            self.base = a
            return
        _, _, cw, ch = viewbox(r["source"], r.get("court_rect"))
        self.tall = ch > cw * 1.12
        if self.tall:
            self.frame = (22, 265, 684, 1194) if v else (47, 108, 512, 859)
        if v:
            box(a, 0, 0, 1080, 6, c)
            text(a, 43, 78, number(r["rank"]), 81, c, slant=0.12)
            text(a, 203, 79, r["title"], 63, PEARL, limit=515, slant=0.062)
            text(a, 1031, 60, r.get("date") or "RALLY    /    " + number(n), 26, PALE, "r", 267)
            text(a, 1031, 110, r.get("venue") or info(r), 27, PEARL, "r", 294)
            line(a, (48, 151), (1030, 151), "385469", 2)
            sideboard(a, r, self.colors, 46, 1034, 201, 35)
            if self.tall:
                if self.ss and has_xy(r):
                    text(a, 739, 556, "俯视图    /    估算", 23, PALE, limit=279)
                    text(a, 739, 1182, "三维球路" if has3(r) else "落点示意", 25, c, limit=272)
                    text(a, 739, 1426, "空心为推算", 23, PALE, limit=290)
                else:
                    text(a, 737, 551, "回合看点", 29, c)
                    lines(a, 737, 661, r["reason"], 32, 302, 11, lead=50)
                    lines(a, 737, 1250, r.get("analysis_limit", ""), 23, 298, 5, c=PALE)
            elif self.ss:
                text(a, 1032, 914, court_label(r) if has_xy(r) else "逐拍回放", 24, PALE, "r", 393)
                if has_xy(r):
                    text(
                        a,
                        44,
                        1420,
                        "实心为可见落点   /   空心为推算   /   虚线为平面示意",
                        22,
                        PALE,
                        limit=930,
                    )
                else:
                    text(a, 48, 1084, "回合看点", 34, c)
                    lines(a, 48, 1198, r["reason"], 45, 978, 3)
                    text(
                        a,
                        48,
                        1412,
                        r.get("analysis_limit") or "没有可核验的落点坐标",
                        25,
                        PALE,
                        limit=975,
                    )
                line(a, (45, 1466), (1032, 1466), "385469", 2)
            else:
                mark(a, 57, 1014, n)
                text(a, 58, 1150, "回合看点", 42, c)
                lines(a, 58, 1268, r["reason"], 51, 964, 3)
                text(a, 58, 1540, r.get("analysis_limit", ""), 27, PALE, limit=962)
            line(a, (48, 1724), (1032, 1724), "31465A")
            label = {
                "court": "球场原声",
                "mixed": "素材原声",
                "unknown": "素材音轨",
                "silent": "回合进度",
            }[r.get("sound", "unknown")]
            text(a, 49, 1781, label, 27, PEARL)
            waveform(a, 231, 1828, 795, clip, self.ss, self.colors, r, self.dur)
            text(a, 1034, 1764, f"{self.dur:.1f} s", 24, PALE, "r")
        else:
            text(a, 33, 49, number(r["rank"]), 57, c, slant=0.12)
            text(a, 151, 51, r["title"], 43, PEARL, limit=540, slant=0.07)
            text(a, 948, 52, site(r), 28, PALE, "c", 501)
            sideboard(a, r, self.colors, 1220, 1891, 53, 28)
            if self.tall:
                text(a, 606, 165, "技术复盘" if self.ss else "回合看点", 37, c)
                text(
                    a,
                    1878,
                    165,
                    court_label(r) if self.ss and has_xy(r) else site(r),
                    24,
                    PALE,
                    "r",
                    901,
                )
                if not self.ss or not has_xy(r):
                    lines(a, 612, 312, r["reason"], 50, 1180, 5)
                    lines(a, 612, 690, r.get("analysis_limit", ""), 29, 1194, 3, c=PALE)
                bar(a, 607, 970, 1272, r, n, True)
                self.base = a
                return
            x = 1610
            text(a, x, 132, "逐拍分析" if self.ss else "回合看点", 33, c)
            if self.ss:
                text(a, x, 680, "单机位估算   /   空心为推算", 18, PALE, limit=275)
            else:
                lines(a, x, 255, r["reason"], 30, 277, 8, lead=49)
                lines(a, x, 705, r.get("analysis_limit", ""), 23, 275, 4, c=PALE)
            bar(a, 1601, 971, 298, r, n, True)
            text(a, 1882, 1035, "TOP " + number(n) + "   /   TENNIS", 24, c, "r", 295)
        self.base = a

    def draw(self, img, t):
        r = self.r
        v = self.v
        c = color_of(r)
        ss = self.ss
        colors = self.colors
        if clean(self.cfg):
            return replace_panels(img, r, self.cfg, t)
        b = self.base.copy()
        x, y, w, h = self.frame
        b[y : y + h, x : x + w] = replace_panels(img, r, self.cfg, t)
        k = sum(s["t"] <= t + 0.0001 for s in ss)
        s = ss[k - 1] if k else None
        before = ss[k - 2] if k > 1 else None
        if not clean(self.cfg):
            trail(b, s, t, r.get("calibration"), self.frame)
        box(b, x, y + h, w, 4, "293E50")
        box(b, x, y + h, max(1, w * sat(t / self.dur)), 4, c)
        if ss:
            name = actor(s) if s else "准备"
            content = name + "    " + (s["action"] if s else "回合开始")
            ink0 = ink(s, colors, r) if s else c
            figures = live_stats(s, before)
            if self.tall:
                if v:
                    text(b, 735, 336, f"{k:02d} / {len(ss):02d}", 43, ink0, limit=291, slant=0.06)
                    dot(b, (749, 413), 8, ink0)
                    text(b, 779, 413, name, 39, PEARL, limit=259)
                    text(b, 739, 478, s["action"] if s else "回合开始", 34, PEARL, limit=282)
                    if has_xy(r):
                        paste(b, route(r, colors, t, 303, 533, 0), 736, 593)
                        paste(b, route(r, colors, t, 315, 184, 35, all_land=False), 727, 1212)
                    numbers(b, 49, 1510, 1007, figures, 55)
                else:
                    if has_xy(r):
                        paste(b, route(r, colors, t, 882, 554, 34, all_land=False), 601, 214)
                        paste(b, route(r, colors, t, 347, 554, 0), 1524, 214)
                    numbers(b, 611, 821, 1270, figures, 49)
                    text(b, 38, 1031, f"{k:02d} / {len(ss):02d}", 36, ink0, limit=153)
                    dot(b, (229, 1031), 7, ink0)
                    text(b, 250, 1031, content, 34, PEARL, limit=420)
            elif v:
                text(b, 47, 913, f"{k:02d}", 41, ink0, slant=0.08)
                text(b, 122, 918, "/ " + str(len(ss)) + " 拍", 26, PALE, limit=103)
                dot(b, (250, 916), 8, ink0)
                text(b, 275, 916, content, 36, PEARL, limit=350)
                if has_xy(r):
                    paste(b, route(r, colors, t, 747, 423, 37, all_land=False), 34, 965)
                    paste(b, route(r, colors, t, 232, 423, 0), 805, 965)
                numbers(b, 49, 1510, 1007, figures, 55)
            else:
                if has_xy(r):
                    paste(b, route(r, colors, t, 290, 472, 0), 1599, 182)
                else:
                    lines(b, 1610, 235, r["reason"], 29, 275, 7)
                for i, (tag, value, unit) in enumerate(figures):
                    yy = 745 + i * 81
                    text(b, 1608, yy, tag, 22, PALE, limit=105)
                    text(
                        b,
                        1880,
                        yy,
                        value + (" " + unit if value not in ["下网", "—"] else ""),
                        31,
                        PEARL,
                        "r",
                        152,
                    )
                text(b, 38, 1031, f"{k:02d} / {len(ss):02d}", 36, ink0, limit=153)
                dot(b, (229, 1031), 7, ink0)
                text(b, 250, 1031, content, 34, PEARL, limit=420)
        if t >= r["decision"] - 0.0002:
            message = verdict(r)
            color = CIT
        else:
            cue = [note for note in r.get("notes", []) if note[0] <= t]
            message = (
                cue[-1][1]
                if cue and not clean(self.cfg)
                else (r.get("context", "") if not clean(self.cfg) else site(r))
            )
            if not message and ss and s:
                message = (
                    f"第 {k} 拍   ·   " + s["action"]
                    if not hero(r)
                    else (
                        "关键拍   /   " + r["title"]
                        if r["key_number"] == k
                        else r.get("context") or info(r) + "    /    " + shotnum(r)
                    )
                )
            if not message:
                message = site(r) or info(r)
            color = PALE
        if v:
            text(b, 49, 1668, message, 32, color, limit=978)
            if r.get("sound") == "silent" or not len(ss):
                box(b, 229, 1826, 795, 3, "57778A")
            line(b, (231 + 795 * t / self.dur, 1786), (231 + 795 * t / self.dur, 1875), CIT, 3)
        else:
            text(b, 1565, 1031, message, 31, color, "r", 833 if ss else 1465)
        return b


def card(cfg, r, pic, v, t=1.0):
    w, h = wh(v)
    c = color_of(r)
    n = cfg["count"]
    colors = mapcolors(cfg, r)
    b = fabric(w, h, c).copy()
    graph = full(cfg) and has_xy(r)
    mark(b, 65 if v else 87, 90, n)
    text(b, w - (65 if v else 88), 91, r.get("date") or "POINT REVIEW", 30, PALE, "r", 540)
    line(b, (60, 149), (w - 60, 149), "365569", 2)
    if v:
        text(b, 52, 287, number(r["rank"]), 175, c, slant=0.128)
        text(b, 355, 227, "入选理由", 33, c)
        text(b, 349, 329, r["title"], 90, PEARL, limit=668, slant=0.068)
        text(b, 64, 454, site(r) or info(r), 33, PALE, limit=946)
        text(b, 64, 529, match(r), 40, PEARL, limit=950)
        frame = (58, 628, 964, 545)
        y = 1337
    else:
        text(b, 73, 314, number(r["rank"]), 196, c, limit=316, slant=0.11)
        text(b, 435, 251, "入选理由", 34, c)
        text(b, 426, 361, r["title"], 84, PEARL, limit=498, slant=0.06)
        text(b, 84, 493, site(r) or info(r), 31, PALE, limit=828)
        text(b, 84, 564, match(r), 37, PEARL, limit=831)
        frame = (965, 218, 892, 527)
        y = 684
    x0, y0, fw, fh = frame
    base = fit(pic, fw, fh)
    if graph:
        wanted = keys(r)
        # Reveal one key route at a time. Full poster preserves all selected markers.
        ts = [r["shots"][u - 1]["t"] for u in wanted]
        stops = [r["shots"][u - 1].get("end", ts[i] + 0.2) for i, u in enumerate(wanted)]
        if wanted and t < 0.69:
            f = min(len(wanted) - 0.001, sat(t / 0.69) * len(wanted))
            k = int(f)
            now = ts[k] + (stops[k] - ts[k]) * (f - k)
        else:
            now = r["end"] - r["start"]
        base = route(r, colors, now, fw, fh, 35, wanted)
    paste(b, base, x0, y0)
    box(b, x0, y0, fw, 4, c)
    if graph:
        text(b, x0 + 16, y0 + 35, court_label(r), 22, PALE, limit=fw - 45)
    if full(cfg) and r.get("shots"):
        jjs = keys(r)
        inc = fw / len(jjs)
        for k, j in enumerate(jjs):
            s = r["shots"][j - 1]
            cc = ink(s, colors, r)
            xp = x0 + inc * k + 19
            yp = y0 + fh + 66
            dot(b, (xp, yp), 19, cc)
            text(b, xp, yp, j, 18, BG, "c", 31)
            text(b, xp + 34, yp, actor(s) + " " + s["action"], 25, PEARL, limit=inc - 68)
    tx = 63 if v else 84
    limit = 947 if v else 835
    box(b, tx, y - 23, 5, 109 if v else 99, CIT)
    lines(b, tx + 23, y, r["reason"], 43 if v else 39, limit - 38, 3)
    text(b, tx + 21, y + 195, verdict(r), 33 if v else 32, CIT, limit=limit - 41)
    if full(cfg) and hero(r):
        s = hero(r)
        vals = live_stats(s, None)
        vals[2] = ("回合拍数", str(len(r["shots"])), "拍")
        if v:
            text(b, 63, 1618, f"第 {r['key_number']} 拍   /   单机位估算", 25, PALE)
            numbers(b, 65, 1685, 972, vals, 58)
        else:
            text(b, x0, y0 + fh + 145, f"第 {r['key_number']} 拍   /   单机位估算", 21, PALE)
            numbers(b, x0, y0 + fh + 193, fw - 25, vals, 39)
    else:
        lines(b, tx, y + 284, r.get("analysis_limit", ""), 22, limit, 2, c=PALE)
    bar(b, tx, h - 63, 964 if v else 845, r, n, True)
    glow = tx + int((964 if v else 845) * sat(t))
    shine(b, glow, h - 60, 31, c)
    return b


def ending(cfg, pics, v):
    w, h = wh(v)
    items = cfg["items"]
    n = len(items)
    b = fabric(w, h, TURQ).copy()
    mark(b, 63, 80, n)
    text(b, w - 63, 81, counts(cfg), 30, PALE, "r", w * 0.55)
    text(
        b,
        57,
        215 if v else 189,
        "五佳回顾" if n == 5 else "十佳回顾" if n == 10 else "精彩回顾",
        64 if v else 55,
        CIT,
        slant=0.07,
    )
    columns = 1 if v or n <= 5 else 2
    total = math.ceil(n / columns)
    top = 315 if v else 264
    rowh = (h - top - (210 if v else 157)) / total
    colw = (w - 2 * 56) / columns
    if not v and n <= 5:
        r = items[-1]
        colw = 901
        img = fit(pics[r["id"]], 870, 490)
        paste(b, img, 987, 264)
        box(b, 987, 264, 870, 4, GOLD)
        text(b, 987, 812, "01    /    " + r["title"], 40, GOLD, limit=852)
        text(b, 987, 879, match(r), 33, PEARL, limit=852)
    for j, r in enumerate(reversed(items)):
        x = 56 + colw * (j // total)
        y = top + (j % total) * rowh
        cy = y + rowh * 0.47
        hh = int(rowh * 0.83)
        ww = min(round(hh * 1.78), round(colw * 0.3))
        paste(b, fit(pics[r["id"]], ww, hh), x, y)
        text(b, x + ww + 23, cy, number(r["rank"]), 53, color_of(r), limit=108, slant=0.12)
        tx = x + ww + 142
        limit = colw - ww - 165
        text(b, tx, cy - 24, r["title"], 38, PEARL, limit=limit)
        text(b, tx, cy + 32, vlabel(r), 24, PALE, limit=limit)
    footer = (
        "轨迹、跑位、球速和净高均为单机位估算，无法判断的项目留空。" if full(cfg) else "感谢回看"
    )
    text(b, 56, h - 103, footer, 28, PALE, limit=w - 112)
    return b


def replace_panels(img, r, cfg, t):
    # Explicit, manually verified rectangles only. Coordinates relative to uncropped content.
    if not r.get("overlays"):
        return img
    result = img.copy()
    bh, bw = img.shape[:2]
    _, _, cw, ch = viewbox(r["source"], r.get("court_rect"))
    scale = min(bw / cw, bh / ch)
    aw, ah = cw * scale, ch * scale
    colors = mapcolors(cfg, r)
    for o in r["overlays"]:
        if t < o.get("start", 0) or t > o.get("end", 1e7):
            continue
        x, y, w, h = o["rect"]
        x, y = pt((bw - aw) / 2 + aw * x, (bh - ah) / 2 + ah * y)
        pw, ph = pt(aw * w, ah * h)
        if pw < 13 or ph < 12:
            continue
        kind = o["kind"]
        cc = color_of(r)
        a = np.full((ph, pw, 3), col(BG), np.uint8)
        if kind == "map" and has_xy(r) and full(cfg):
            a = route(r, colors, t, pw, ph, 0)
        elif kind == "label" or kind == "map":
            a = fabric(pw, ph, cc).copy()
            text(
                a,
                pw / 2,
                ph * 0.47,
                "TOP " + number(cfg["count"]),
                max(10, int(ph * 0.31)),
                cc,
                "c",
                pw * 0.83,
                True,
                0.08,
            )
        else:
            box(a, 0, 0, pw, max(2, int(pw / 90)), cc)
            text(
                a,
                pw * 0.08,
                ph * 0.19,
                info(r) + "   /   " + ("赛果" if r.get("score") else "对阵"),
                max(12, int(ph * 0.12)),
                PALE,
                limit=pw * 0.82,
            )
            for i, names in enumerate(r["teams"]):
                yy = ph * (0.44 + i * 0.24)
                dot(a, (pw * 0.084, yy), max(3, pw * 0.017), colors[names[0]])
                text(
                    a,
                    pw * 0.15,
                    yy,
                    " / ".join(names),
                    max(11, int(ph * 0.14)),
                    PEARL,
                    limit=pw * 0.72,
                )
            text(
                a,
                pw * 0.073,
                ph * 0.887,
                r.get("score") or r["title"],
                max(11, int(ph * 0.112)),
                cc,
                limit=pw * 0.82,
            )
        paste(result, a, x, y)
    return result
