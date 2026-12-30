"""Render reviewed Top Plays. Runs locally, emits a source soundtrack and optional authorized mix."""

from __future__ import annotations

import argparse
import contextlib
import csv
import math
import re
import subprocess as sp
import tempfile
import wave
from pathlib import Path

import cv2 as cv
import numpy as np
from design import (
    Live,
    card,
    clean,
    color_of,
    cover,
    ending,
    full,
    gate,
    match,
    number,
    replace_panels,
    swipe,
    title,
    verdict,
)
from local_media import (
    AUDIO,
    RATE,
    audio,
    check,
    cmd,
    file,
    folder,
    font_source,
    image,
    jpeg,
    load,
    media_in,
    meta,
    pp,
    run,
    safe_csv,
    save,
    say,
    stream,
)
from paint import BG, GOLD, PALE, PEARL, actor, col, line, lines, paste, rect, text, wh
from PIL import Image
from rank import validate


def timeline(cfg, fps):
    seq = []

    def add(kind, r, duration):
        index = sum(row[3] for row in seq)
        frames = max(1, math.ceil(duration * fps - 0.00001))
        seq.append((kind, r, index, frames))

    add("cover", None, 1.8)
    for r in cfg["items"]:
        add("gate", r, 1.7)
        add("live", r, r["end"] - r["start"])
        if not clean(cfg):
            add("poster", r, min(7, max(4.5, 1.3 + len(r["reason"]) / 10)))
    add("end", None, 3.8 if cfg["count"] <= 5 else 5.2)
    return seq


def sizes(layout):
    if layout == "both":
        return [True, False]
    return [layout == "vertical"]


def video_name(v):
    return "竖版" if v else "横版"


def framesource(r, fps, n, w, h):
    frames = 0
    last = None
    for fr in stream(r["source"], r["start"], fps, n, w, h, crop=r.get("court_rect")):
        last = fr
        yield fr
        frames += 1
    check(
        frames > 0 and (n - frames) <= max(2, math.ceil(fps * 0.065)),
        "Short source or invalid timestamp. Inspect " + r["id"],
    )
    for j in range(frames, n):
        yield last


def wavfile(path, pcm):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        for j in range(0, len(pcm), RATE * 10):
            f.writeframes(
                np.rint(np.clip(pcm[j : j + RATE * 10], -1, 1) * 32765).astype("<i2").tobytes()
            )


def fades(a, duration):
    n = min(round(duration * RATE), len(a) // 2)
    if n:
        f = np.linspace(0, 1, n, dtype=np.float32)[:, None]
        a[:n] *= f
        a[-n:] *= f[::-1]
    return a


def normalized(a, target):
    # Limit gain on quiet recordings and tame unusually loud beds.
    level = math.sqrt(float(np.mean(a * a)))
    check(level > 1.0e-6, "Optional track contains no usable audio")
    return a * min(3.0, target / level, 0.72 / max(0.0001, float(np.max(np.abs(a)))))


def sound(cfg, tmp, seq, fps, music=None, effect=None):
    idx = lambda f: round(RATE * f / fps)
    total = idx(sum(s[3] for s in seq))
    channels = {}
    court = np.zeros((total, 2), np.float32)
    duck = np.ones(total, np.float32)
    all_court = True
    for kind, r, j, n in seq:
        if kind != "live":
            continue
        lo, hi = idx(j), idx(j + n)
        clip = court[lo:hi]
        if r.get("sound") != "court":
            all_court = False
        if r.get("sound") != "silent":
            start = r["start"] + r.get("audio_shift", 0.0)
            lag = max(0, -round(start * RATE))
            length = r["end"] - r["start"] - lag / RATE
            check(length > 0, "Audio shift outside clip")
            src = audio(r["source"], max(0, start), length)
            amount = min(len(src), len(clip) - lag)
            check(
                amount >= round(length * RATE) - int(0.14 * RATE),
                "Audio stops before video in " + r["id"],
            )
            clip[lag : lag + amount] = fades(src[:amount], 0.012)
            channels[r["id"]] = clip
        duck[lo:hi] = 0.36
        if music:
            for sh in r.get("shots", []):
                center = lo + round(RATE * sh["t"])
                duck[max(lo, center - int(0.12 * RATE)) : min(hi, center + int(0.175 * RATE))] = (
                    0.19
                )
    tracks = {}
    if channels:
        label = "球场原声" if all_court else "素材音轨"
        tracks[label] = tmp / "source.wav"
        wavfile(tracks[label], court)
    else:
        tracks["无声"] = None
    if music or effect:
        mix = court.copy()
        if music:
            bed = audio(file(music, kinds=AUDIO), 0, total / RATE)
            check(
                len(bed) > 0 and len(bed) >= total - 0.15 * RATE,
                "Music is shorter than the film. Supply a full-length original bed.",
            )
            amt = min(len(bed), total)
            gain = cv.blur(duck[:, None], (1, round(RATE * 0.22)))
            mix[:amt] += fades(normalized(bed[:amt], 0.095), 0.62) * gain[:amt]
        if effect:
            fx = fades(normalized(audio(file(effect, kinds=AUDIO), 0, 1.7), 0.12), 0.018)
            for name, r, j, n in seq:
                if name not in ("gate", "poster"):
                    continue
                lo = idx(j)
                hi = min(lo + len(fx), idx(j + n))
                mix[lo:hi] += fx[: hi - lo] * (0.60 if name == "poster" else 1)
        # Attenuate only peaks. Do not normalize the base sound by the music level.
        hot = np.abs(mix) > 0.84
        mix[hot] = np.sign(mix[hot]) * (0.84 + 0.13 * np.tanh((np.abs(mix[hot]) - 0.84) / 0.13))
        label = "配乐音效" if music and effect else "配乐" if music else "音效"
        tracks[label] = tmp / "mix.wav"
        wavfile(tracks[label], mix)
    return channels, tracks


def chapters(seq, fps, temp):
    def safe(s):
        return re.sub(r"([=;#\\])", r"\\\1", str(s).replace("\r", " ").replace("\n", " "))

    rows = [";FFMETADATA1"]
    heads = [
        (
            j,
            "开场"
            if k == "cover"
            else "回顾"
            if k == "end"
            else number(r["rank"]) + "  " + r["title"],
        )
        for k, r, j, n in seq
        if k in ("gate", "cover", "end")
    ]
    stops = [j for j, s in heads[1:]] + [sum(q[3] for q in seq)]
    for (j, s), end in zip(heads, stops):
        rows.extend(
            ["[CHAPTER]", f"TIMEBASE=1/{fps}", f"START={j}", f"END={end}", "title=" + safe(s)]
        )
    p = temp / "chapters.txt"
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return p


def encoder(path, width, height, fps, draft=False):
    args = cmd(
        "-n",
        "-f",
        "rawvideo",
        "-s",
        f"{width}x{height}",
        "-pix_fmt",
        "bgr24",
        "-r",
        fps,
        "-i",
        "-",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        22 if draft else 16,
        "-threads",
        "4",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        path,
    )
    return sp.Popen(args, stdin=sp.PIPE, bufsize=2**20)


@contextlib.contextmanager
def encode(path, width, height, fps, draft=False):
    proc = encoder(path, width, height, fps, draft)
    try:

        def send(fr):
            check(fr.dtype == np.uint8 and fr.ndim == 3 and fr.shape[2] == 3, "Expected BGR image")
            if fr.shape[:2] != (height, width):
                fr = cv.resize(fr, (width, height), interpolation=cv.INTER_AREA)
            proc.stdin.write(np.ascontiguousarray(fr).data)

        yield send
    finally:
        try:
            proc.stdin.close()
        finally:
            code = proc.wait()
    check(code == 0, "Encoding failed")


def movie(cfg, seq, pics, channels, v, fps, path, draft=False):
    w, h = wh(v)
    prev = None
    sw = max(1, round(fps * 0.23))
    with encode(path, w // 2 if draft else w, h // 2 if draft else h, fps, draft) as send:
        for kind, r, pos, n in seq:
            if kind == "live":
                say(
                    video_name(v) + "  " + number(r["rank"]) + "  " + r["id"] + "  " + pp(pos / fps)
                )
                live = Live(cfg, r, v, channels.get(r["id"]))
                for i, fr in enumerate(framesource(r, fps, n, *live.frame[2:])):
                    prev = live.draw(fr, i / fps)
                    send(prev)
                continue
            if kind == "end":
                still = ending(cfg, pics, v)
            color = color_of(r) if r else GOLD
            old = prev
            for i in range(n):
                t = i / max(1, n - 1)
                if kind == "gate":
                    img = gate(cfg, r, pics[r["id"]], v, t)
                elif kind == "poster":
                    img = card(cfg, r, pics[r["id"]], v, t)
                elif kind == "end":
                    img = still
                else:
                    img = cover(cfg, pics, w, h, i / fps)
                prev = swipe(old, img, i / sw, color) if i < sw and old is not None else img
                send(prev)


def mux(tmp, dest, wav, chap):
    args = ["-n", "-i", tmp]
    if wav:
        args.extend(["-i", wav])
    args.extend(["-f", "ffmetadata", "-i", chap, "-map", "0:v:0"])
    if wav:
        args.extend(["-map", "1:a:0", "-c:a", "aac", "-b:a", "224k", "-ar", RATE])
    run(
        *args,
        "-map_metadata:g",
        "-1",
        "-map_chapters",
        2 if wav else 1,
        "-c:v",
        "copy",
        "-movflags",
        "+faststart",
        dest,
    )


def verify(p, total, fps, with_audio):
    m = meta(p)
    check(
        abs(m["duration"] - total) <= 0.07 + 1 / fps and m["audio"] == with_audio,
        "Unexpected output length or audio in " + p.name,
    )
    # Force full A/V decode. Count decoded frames independently of container duration.
    out = run(
        "-xerror",
        "-i",
        p,
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-progress",
        "pipe:1",
        "-nostats",
        "-f",
        "null",
        "-",
        get=True,
    )
    found = re.findall(rb"(?m)^frame=\s*(\d+)", out)
    check(found and int(found[-1]) == round(fps * total), "Frame count mismatch in " + p.name)
    return dict(name=p.name, frames=int(found[-1]), **m)


def singles(p, seq, fps, folder0, audio_ok):
    folder0.mkdir(exist_ok=True, parents=True)
    start = {r["id"]: j for k, r, j, n in seq if k == "gate"}
    live = {r["id"]: j for k, r, j, n in seq if k == "live"}
    finals = {r["id"]: j + n for k, r, j, n in seq if k in ("live", "poster")}
    result = []
    for k, r, j, n in seq:
        if k != "live":
            continue
        key = r["id"]
        a = start[key] + max(1, round(fps * 0.23))
        b = finals[key]
        check(a < live[key] < b, "Invalid chapter")
        name = folder0 / (number(r["rank"]) + ".mp4")
        run(
            "-n",
            *media_in(p, a / fps),
            "-t",
            (b - a) / fps,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            name,
        )
        result.append(
            dict(verify(name, (b - a) / fps, fps, audio_ok), name=folder0.name + "/" + name.name)
        )
    return result


def stills(cfg, pics, dst, layout, posters):
    parts = dst / "封面"
    parts.mkdir()
    for w, h, name in [
        (1080, 1920, "9x16"),
        (1920, 1080, "16x9"),
        (1200, 1600, "3x4"),
        (1600, 1200, "4x3"),
    ]:
        jpeg(parts / (name + ".jpg"), cover(cfg, pics, w, h), 96)
    if posters:
        pts = dst / "入选海报"
        pts.mkdir()
        for v in sizes(layout):
            for r in cfg["items"]:
                jpeg(
                    pts / (number(r["rank"]) + "-" + video_name(v) + ".jpg"),
                    card(cfg, r, pics[r["id"]], v),
                    96,
                )


def tables(cfg, dst, seq, fps):
    with (dst / "回合索引.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "名次",
                "标题",
                "正片实拍开始",
                "关键拍",
                "死球",
                "日期",
                "地点",
                "对阵与已知赛果",
                "结尾",
                "入选理由",
                "可见依据",
                "分析限制",
            ]
        )
        for k, r, i, n in seq:
            if k != "live":
                continue
            base = i / fps
            writer.writerow(
                map(
                    safe_csv,
                    [
                        r["rank"],
                        r["title"],
                        pp(base),
                        pp(base + r["key"]),
                        pp(base + r["decision"]),
                        r.get("date", ""),
                        r.get("venue", ""),
                        match(r),
                        verdict(r),
                        r["reason"],
                        r["evidence"],
                        r.get("analysis_limit", ""),
                    ],
                )
            )
    if full(cfg) and any(r.get("shots") for r in cfg["items"]):
        with (dst / "逐拍复盘.csv").open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "名次",
                    "拍次",
                    "正片时间",
                    "回合秒数",
                    "球员或队伍",
                    "动作",
                    "终点状态",
                    "落点横向m",
                    "离近端底线m",
                    "估算水平均速km/h",
                    "估算净高m",
                    "三维示意",
                ]
            )
            for k, r, i, n in seq:
                if k != "live":
                    continue
                for j, s in enumerate(r.get("shots", []), 1):
                    land = [round(x, 2) for x in s["land"]] if "land" in s else ["", ""]
                    writer.writerow(
                        map(
                            safe_csv,
                            [
                                r["rank"],
                                j,
                                pp(i / fps + s["t"]),
                                round(s["t"], 3),
                                actor(s),
                                s["action"],
                                state(s),
                                *land,
                                s.get("speed", ""),
                                s.get("gap", ""),
                                "有" if s.get("xyz") else "",
                            ],
                        )
                    )


def state(s):
    return {
        "visible": "可见落点",
        "estimated": "推算落点",
        "unknown": "未定位",
        "volley": "被截击",
        "net": "下网",
    }[s.get("result", "unknown")]


def booklet(cfg, pics, dst):
    # Rasterized CJK pages preserve typography without redistributing local fonts.
    pages = []

    def page(frame):
        pages.append(Image.fromarray(cv.cvtColor(frame, cv.COLOR_BGR2RGB)))

    page(cover(cfg, pics, 1200, 1600))
    for r in cfg["items"]:
        base = card(cfg, r, pics[r["id"]], False)
        shots = r.get("shots", []) if full(cfg) else []
        for start in range(0, max(1, len(shots)), 10):
            c = color_of(r)
            im = np.full((1600, 1200, 3), col(BG), np.uint8)
            paste(im, cv.resize(base, (1200, 675), interpolation=cv.INTER_AREA), 0, 0)
            if shots:
                xpos = (47, 134, 278, 446, 646, 853, 1024)
                for x, label in zip(
                    xpos, ("拍", "时间", "击球方", "动作", "终点", "均速 km/h", "净高 m")
                ):
                    text(im, x, 741, label, 25, PALE, limit=139)
                for k, s in enumerate(shots[start : start + 10]):
                    y = 805 + k * 58
                    j = k + start + 1
                    if j == r.get("key_number"):
                        rect(im, 32, y - 27, 1130, 55, c, 0.14)
                    line(im, (34, y - 30), (1166, y - 30), "254151", 1)
                    for u, (x, value) in enumerate(
                        zip(
                            xpos,
                            (
                                number(j),
                                f"{s['t']:.2f} s",
                                actor(s),
                                s["action"],
                                state(s),
                                s.get("speed", "—"),
                                s.get("gap", "—"),
                            ),
                        )
                    ):
                        limit = ([*xpos[1:], 1165][u] - x) - 9
                        text(im, x, y, value, 27, c if u == 0 else PEARL, limit=limit)
            else:
                text(im, 57, 805, "复盘依据", 41, c)
                lines(im, 57, 925, r["evidence"], 38, 1070, 4)
                lines(im, 57, 1197, r.get("analysis_limit", ""), 30, 1070, 3, c=PALE)
            if shots:
                lines(im, 50, 1403, r["evidence"], 27, 1080, 2, c=PALE)
                text(
                    im,
                    50,
                    1503,
                    "时间以本回合实拍开始为零。均速指水平方向，球速、轨迹及净高均为单机位估算。",
                    24,
                    PALE,
                    limit=1080,
                )
            text(im, 50, 1554, "TENNIS   /   TOP " + number(cfg["count"]), 22, c)
            text(im, 1151, 1554, number(len(pages) + 1), 22, c, "r")
            page(im)
    with (dst / "技术手册.pdf").open("xb") as handle:
        pages[0].save(
            handle,
            "PDF",
            save_all=True,
            append_images=pages[1:],
            resolution=150.0,
            quality=93,
            title=title(cfg),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ready")
    parser.add_argument("--out", help="New export directory")
    parser.add_argument("--layout", choices=["both", "vertical", "horizontal"], default="both")
    parser.add_argument("--fps", type=int, choices=[24, 25, 30, 50, 60], default=30)
    parser.add_argument("--draft", action="store_true", help="12 fps half-size review encode")
    parser.add_argument("--music", help="Full-length local original or user-supplied soundtrack")
    parser.add_argument("--effect", help="Local authorized transition sound")
    parser.add_argument(
        "--singles",
        action="store_true",
        help="One chapter MP4 per point and layout, original track",
    )
    parser.add_argument("--posters", action="store_true")
    parser.add_argument("--booklet", action="store_true")
    parser.add_argument("--stills-only", action="store_true")
    parser.add_argument(
        "--duration", action="store_true", help="Print film length without writing any files"
    )
    args = parser.parse_args()
    base = Path(args.ready).expanduser().resolve()
    cfg = validate(load(base), base.parent)
    fps = 12 if args.draft else args.fps
    seq = timeline(cfg, fps)
    duration = sum(s[3] for s in seq) / fps
    say(f"{duration:.3f} s    {fps} fps")
    if args.duration:
        return
    check(args.out, "Supply --out for export")
    check(
        not args.stills_only or not (args.singles or args.music or args.effect),
        "No sound or single clips in stills-only mode",
    )
    font_source()
    pics = {
        r["id"]: replace_panels(
            image(r["source"], r["start"] + r["key"], 1280, 720, crop=r.get("court_rect")),
            r,
            cfg,
            r["key"],
        )
        for r in cfg["items"]
    }
    dst = folder(args.out)
    stills(cfg, pics, dst, args.layout, args.posters)
    tables(cfg, dst, seq, fps)
    if args.booklet:
        booklet(cfg, pics, dst)
    report = {
        "count": cfg["count"],
        "mode": cfg.get("mode", "full"),
        "draft": args.draft,
        "duration": duration,
        "fps": fps,
        "movies": [],
        "singles": [],
    }
    if not args.stills_only:
        with tempfile.TemporaryDirectory(prefix=".render-", dir=dst) as work:
            tmp = Path(work)
            chap = chapters(seq, fps, tmp)
            channels, tracks = sound(cfg, tmp, seq, fps, args.music, args.effect)
            for v in sizes(args.layout):
                raw = tmp / (video_name(v) + ".mp4")
                movie(cfg, seq, pics, channels, v, fps, raw, args.draft)
                for ix, (name, path) in enumerate(tracks.items()):
                    out = dst / (
                        ("预览-" if args.draft else "") + video_name(v) + "-" + name + ".mp4"
                    )
                    mux(raw, out, path, chap)
                    report["movies"].append(verify(out, duration, fps, path is not None))
                    if args.singles and ix == 0:
                        report["singles"].extend(
                            singles(
                                out, seq, fps, dst / ("单球-" + video_name(v)), path is not None
                            )
                        )
                raw.unlink()
    save(dst / "export.json", report)
    say(str(dst))


if __name__ == "__main__":
    main()
