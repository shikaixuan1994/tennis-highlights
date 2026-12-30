"""Find unverified point windows or review specific source frames. Always review before ranking."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import cv2 as cv
import numpy as np
from local_media import (
    VIDEOS,
    audio,
    check,
    file,
    folder,
    font,
    image,
    media_in,
    meta,
    pp,
    run,
    save,
    say,
    stream,
)
from PIL import Image, ImageDraw


def sheet(p, times, dest, columns=4, w=352, h=198):
    check(len(times) > 0, "No timestamps")
    out = Image.new("RGB", (columns * w, (h + 32) * math.ceil(len(times) / columns)), "#081722")
    draw = ImageDraw.Draw(out)
    for k, t in enumerate(times):
        im = image(p, t, w, h)
        a, b = k % columns * w, k // columns * (h + 32)
        out.paste(Image.fromarray(im[:, :, ::-1]), (a, b))
        draw.text((a + 9, b + h + 3), f"{k + 1:02d}   {pp(t)}", font=font(17, True), fill="#e2f66d")
    with dest.open("xb") as f:
        out.save(f, "JPEG", quality=96)


def trim_preview(p, start, end, dest):
    check(start >= 0 and end > start and end <= meta(p)["duration"] + 0.02, "Invalid preview range")
    run(
        "-n",
        *media_in(p, start),
        "-t",
        end - start,
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-sn",
        "-dn",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-vf",
        "scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        dest,
    )


def transients(p):
    # Short high-frequency attacks are only candidate times. No interpretation of the audio as a rally outcome.
    md = meta(p)
    peaks = []
    if not md["audio"]:
        return peaks
    for start in range(0, math.ceil(md["duration"]), 150):
        length = min(150.0, md["duration"] - start)
        if length < 0.1:
            continue
        try:
            x = audio(p, start, length, 16000, 1)[:, 0]
        except ValueError:
            continue
        x = np.diff(x, prepend=x[0])
        n = len(x) // 160
        if n < 12:
            continue
        f = 10 * np.log10(1e-10 + (x[: n * 160].reshape(-1, 160) ** 2).mean(1))
        base = np.convolve(np.pad(f, (16, 16), mode="edge"), np.ones(33) / 33, mode="valid")
        a = f - base
        idx = np.where(
            (a > max(5, np.percentile(a, 89)))
            & (f > max(-72, np.percentile(f, 66)))
            & (a >= np.roll(a, 1))
            & (a >= np.roll(a, -1))
        )[0]
        kept = np.zeros(n, dtype=bool)
        mask = kept.copy()
        for j in idx[np.argsort(-(a[idx] + 0.18 * f[idx]))]:
            if mask[j]:
                continue
            kept[j] = True
            mask[max(0, j - 34) : j + 35] = True
        peaks.extend(round(start + (i + 0.5) / 100, 3) for i in np.flatnonzero(kept))
    return peaks


def visual(p, freq=8):
    md = meta(p)
    n = math.ceil(md["duration"] * freq)
    last = None
    diff = []
    motion = []
    dark = []
    both = []
    for im in stream(p, 0, freq, n, 256, 144):
        frame = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
        if last is None:
            last = frame
        delta = cv.absdiff(frame, last)
        diff.append(float(np.mean(delta > 28)))
        motion.append(float(np.mean(delta[50:] > 18)))
        # A simultaneous jump in opposite HUD corners and the player region can
        # reveal points even when the camera is fixed and the backdrop identical.
        l = float(np.mean(delta[:49, :74] > 18))
        r = float(np.mean(delta[:75, 214:253] > 18))
        both.append(max(l, r) > 0.078 and min(l, r) > 0.017 and motion[-1] > 0.021)
        dark.append(float(np.mean(frame)) < 13)
        last = frame
    diff = np.array(diff)
    motion = np.array(motion)
    if not len(diff):
        return [], []
    median = np.median(diff)
    stable = np.median(motion) < 0.06
    ids = np.flatnonzero(
        (diff > max(0.14, median * 8))
        | (np.diff(np.array(dark, int), prepend=dark[0]) != 0)
        | (np.array(both) & stable)
    )
    return [round(float(i) / freq, 3) for i in ids], motion


def windows(p, kind):
    md = meta(p)
    length = md["duration"]
    if kind == "clips":
        return [(0.0, length, 0, "已挑片段，核对首尾")], [], []
    sounds = transients(p)
    freq = 8 if kind == "highlights" else 3
    edges, m = visual(p, freq)
    stops = []
    result = []
    for t in edges:
        if t >= 0.25 and t <= length - 0.9 and (not stops or t - stops[-1] > 1.45):
            stops.append(t)
    breaks = [0.0, *stops, length] if kind == "highlights" else [0.0, length]
    lead = breaks[1] if len(breaks) > 2 and breaks[1] < 1.4 else None
    if lead is not None:
        breaks.pop(0)

    def add(a, b, n, why):
        if b - a > 48:
            # A lower-motion valley is a navigation bookmark, not a confirmed point boundary.
            pos = a
            while b - pos > 42:
                left, right = round((pos + 16) * freq), min(len(m), round((pos + 36) * freq))
                if right <= left:
                    break
                levels = np.convolve(m, np.ones(2 * freq) / (2 * freq), "same")
                mid = (left + int(np.argmin(levels[left:right]))) / freq
                result.append(
                    (
                        round(pos, 3),
                        round(mid + 2.25, 3),
                        sum(pos <= z < mid + 2.25 for z in sounds),
                        "分段巡检，跨界长回合须合并",
                    )
                )
                pos = mid - 2.25
            a = pos
            n = sum(a <= z < b for z in sounds)
        if b - a > 0.1:
            result.append((round(a, 3), round(b, 3), n, why))

    for a, b in zip(breaks, breaks[1:]):
        attacks = [t for t in sounds if a <= t < b]
        if b - a <= 42 and kind == "highlights":
            add(a, b, len(attacks), "已有高光，检查是否含多分或慢放")
            continue
        # A long rally is never automatically ended at a fixed duration.
        idx = (
            [0]
            + [i for i in range(1, len(attacks)) if attacks[i] - attacks[i - 1] > 4.4]
            + [len(attacks)]
        )
        found = 0
        for i, j in zip(idx, idx[1:]):
            if j - i < 2:
                continue
            lo = max(a, attacks[i] - 2.75)
            hi = min(b, attacks[j - 1] + 3.5)
            add(lo, hi, j - i, "声响较密，需拆分" if hi - lo > 48 else "击球声候选，需核对")
            found += 1
        if (
            not found
            or not md["audio"]
            or (len(attacks) > 0 and max(np.diff([a, *attacks, b])) > 22)
        ):
            # Also keep soundless/quiet sections; a serve or one volley can decide a point.
            for lo in np.arange(a, b, 24.0):
                hi = min(b, lo + 28.0)
                if found and any(
                    min(hi, v) - max(lo, u) > 0.68 * (hi - lo) for u, v, _, _ in result
                ):
                    continue
                add(lo, hi, 0, "画面巡检，注意发球直得和截击")
    if not result:
        add(0.0, length, 0, "短片，检查完整性")
    return result, sounds, edges


def draft(source, start, end, uid):
    return {
        "id": uid,
        "source": str(source),
        "start": round(float(start), 5),
        "end": round(float(end), 5),
        "teams": [[], []],
        "venue": "",
        "date": "",
        "score": "",
        "reviewed": False,
        "complete": False,
        "decision": None,
        "winner": None,
        "finish": "",
        "evidence": "",
        "title": "",
        "reason": "",
        "key": None,
        "contributors": [],
        "ratings": [],
        "shots": [],
        "tracks": {},
    }


def baseplan(count):
    return {
        "schema": "tennis-top-plays/1",
        "count": count,
        "title": "",
        "subject": "personal",
        "stars": [],
        "rule": "impact",
        "items": [],
    }


def discover(args):
    dst = folder(args.out)
    paths = []
    for given in args.paths:
        p = Path(given).expanduser().resolve()
        if p.is_dir():
            paths.extend(
                sorted(
                    q
                    for q in p.glob("**/*" if args.recursive else "*")
                    if not q.is_symlink()
                    and q.is_file()
                    and q.suffix.lower() in VIDEOS
                    and dst not in q.parents
                    and not q.name.startswith(".")
                )
            )
        else:
            paths.append(file(p))
    paths = list(dict.fromkeys(paths))
    check(paths, "No video inputs")
    report = baseplan(args.count)
    report["origin"] = args.kind
    report["sources"] = []
    for i, p in enumerate(paths, 1):
        key = f"V{i:03d}"
        md = meta(p)
        length = md["duration"]
        times = [min(max(0, length * z), max(0, length - 0.15)) for z in (0.03, 0.27, 0.54, 0.85)]
        sheet(p, times, dst / (key + ".jpg"), columns=2, w=496, h=279)
        found, sounds, edges = windows(p, args.kind)
        lead = found[0][0] if found[0][0] > 0 else 0.0
        report["sources"].append(
            dict(
                id=key,
                file=str(p),
                **md,
                onsets=sounds,
                possible_cuts=edges,
                inspect_first_seconds=lead,
            )
        )
        for j, (start, end, n, why) in enumerate(found, 1):
            d = draft(p, start, end, f"{key}-R{j:03}")
            d.update(hint=why, attacks=n, sound="unknown" if md["audio"] else "silent")
            report["items"].append(d)
        say(f"{key}  {p.name}  {length:.2f} s  {len(found)} review windows")
    save(dst / "candidates.json", report)
    say(f"{dst}/candidates.json   候选窗口需要回看。短分、静音区、重叠窗口和相邻文件另行检查。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan")
    s.add_argument("paths", nargs="+")
    s.add_argument("--kind", choices=["raw", "highlights", "clips"], required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--count", type=int, choices=[5, 10], default=5)
    s.add_argument("--recursive", action="store_true")
    r = sub.add_parser("review")
    r.add_argument("path")
    r.add_argument("--out", required=True)
    r.add_argument("--start", type=float, required=True)
    r.add_argument("--end", type=float, required=True)
    r.add_argument("--frames", type=int, default=12)
    r.add_argument("--wide", action="store_true")
    r.add_argument("--video", action="store_true")
    args = parser.parse_args()
    if args.command == "scan":
        return discover(args)
    p = file(args.path)
    dst = folder(args.out)
    check(
        0 <= args.start < args.end <= meta(p)["duration"] + 0.02 and 2 <= args.frames <= 64,
        "Check start, end and number of frames",
    )
    times = np.linspace(args.start, args.end, args.frames, endpoint=False)
    sheet(
        p,
        times,
        dst / "review.jpg",
        2 if args.wide else 4,
        960 if args.wide else 424,
        540 if args.wide else 238,
    )
    if args.video:
        trim_preview(p, args.start, args.end, dst / "review.mp4")
    say(str(dst))


if __name__ == "__main__":
    main()
