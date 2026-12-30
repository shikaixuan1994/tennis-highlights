"""Locate moving yellow-green ball candidates in a short, fixed-camera rally.
Outputs evidence only. No proposal is a verified contact, player identity or line call.
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict

import cv2 as cv
import numpy as np
from local_media import check, file, folder, jpeg, meta, pp, save, say, stream


def proposals(before, now, after, w, box):
    (prev, prevgray), (im, gray), (post, postgray) = before, now, after
    active = cv.max(cv.absdiff(gray, prevgray), cv.absdiff(gray, postgray))
    # A tennis ball usually has little blue in comparison with its red and green.
    # Work in BGR so faded and motion-blurred balls can survive in the set.
    b, g, r = cv.split(im)
    yellow = cv.subtract(cv.min(g, r), b)
    contrast = cv.subtract(g, cv.blur(g, (19, 19)))
    temp = cv.max(cv.subtract(g, prev[:, :, 1]), cv.subtract(g, post[:, :, 1]))
    keep = (g >= 97) & (r >= 53) & (cv.subtract(g, r) < 112) & (cv.subtract(r, g) < 6)
    keep &= (active >= 11) & (temp >= 8) & (yellow > 13) & (contrast >= 7)
    if box is not None:
        a, c, d, e = box
        keep[:c] = False
        keep[e:] = False
        keep[:, :a] = False
        keep[:, d:] = False
    n, labels, st, cent = cv.connectedComponentsWithStats(keep.astype("uint8"), 8)
    hits = []
    for j in range(1, n):
        x, y, c, d, size = map(int, st[j])
        if (
            size < 2
            or size > (w * 0.025) ** 2
            or c > w * 0.05
            or d > w * 0.04
            or size < 0.2 * c * d
        ):
            continue
        region = np.s_[y : y + d, x : x + c]
        take = labels[region] == j

        def avg(z, region=region, take=take):
            return float(np.mean(z[region][take]))

        q = (0.7 * avg(yellow) + 0.53 * avg(contrast) + 0.35 * avg(temp)) * (
            0.4 + 0.6 * min(1, size / 8)
        )
        if q < 37:
            continue
        hits.append((round(q, 2), round(cent[j, 0], 2), round(cent[j, 1], 2), size))
    return sorted(hits, reverse=True)[:12]


def observe(path, start, end, w, fps, roi):
    m = meta(path)
    h = round(w * m["height"] / m["width"] / 2) * 2
    region = None
    if roi:
        a, b, c, d = roi
        check(0 <= a < c <= 1 and 0 <= b < d <= 1, "ROI needs fractional left top right bottom")
        region = (round(a * w), round(b * h), round(c * w), round(d * h))
    frames = round((end - start) * fps)
    check(2 <= frames <= 7200, "Use a short rally")
    parts = []
    thumbs = {}
    a = b = None
    for j, im in enumerate(stream(path, start, fps, frames, w, h)):
        c = (im, cv.cvtColor(im, cv.COLOR_BGR2GRAY))
        if b is not None:
            pts = proposals(a or b, b, c, w, region)
            parts.append(pts)
        if j % max(1, round(fps)) == 0:
            thumbs[j] = (
                cv.resize(im, (576, 324), interpolation=cv.INTER_AREA)
                if 1.65 < w / h < 1.90
                else cv.resize(im, (576, round(h * 576 / w)), interpolation=cv.INTER_AREA)
            )
        a, b = b, c
    if b is not None:
        parts.append(proposals(a or b, b, b, w, region))
    # Score short tracks by proximity to constant velocity. Shoelaces,
    # reflections, banners and other courts can still generate false matches.
    kept = defaultdict(set)
    for j in range(1, len(parts) - 1):
        for delta in (1, 2):
            if j - delta < 0 or j + delta >= len(parts):
                continue
            for ib, (_, bx, by, _) in enumerate(parts[j]):
                for ia, (_, ax, ay, _) in enumerate(parts[j - delta]):
                    dist = math.hypot(ax - bx, ay - by)
                    if dist < 0.0009 * w or dist > w * min(0.21, delta * 2.85 / fps):
                        continue
                    for ic, (_, cx, cy, _) in enumerate(parts[j + delta]):
                        if math.hypot(2 * bx - ax - cx, 2 * by - ay - cy) > max(
                            2.4, w * 0.0025 + dist * 0.23
                        ):
                            continue
                        if math.hypot(ax - cx, ay - cy) < dist * 1.12:
                            continue
                        kept[j - delta].add(ia)
                        kept[j].add(ib)
                        kept[j + delta].add(ic)
    return w, h, parts, kept, thumbs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--out", required=True)
    parser.add_argument("--start", required=True, type=float)
    parser.add_argument("--end", required=True, type=float)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--fps", type=float)
    parser.add_argument("--roi", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = parser.parse_args()
    p = file(args.video)
    m = meta(p)
    fps = args.fps or min(60, m["fps"] or 30)
    check(
        400 <= args.width <= 3840
        and 5 <= fps <= 120
        and 0 <= args.start < args.end <= m["duration"] + 0.02,
        "Check size, fps or time range",
    )
    w, h, parts, kept, thumbs = observe(p, args.start, args.end, args.width, fps, args.roi)
    dst = folder(args.out)
    with (dst / "candidates.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "sample",
                "source_s",
                "relative_s",
                "x_px",
                "y_px",
                "strength",
                "area_px",
                "smooth_motion",
            ]
        )
        for j, points in enumerate(parts):
            for k, (q, x, y, size) in enumerate(points):
                writer.writerow(
                    [
                        j,
                        round(args.start + j / fps, 6),
                        round(j / fps, 6),
                        x,
                        y,
                        q,
                        size,
                        int(k in kept.get(j, set())),
                    ]
                )
    idx = list(thumbs)
    for k, j in enumerate(idx):
        im = thumbs[j]
        height, width = im.shape[:2]
        stop = idx[k + 1] if k + 1 < len(idx) else len(parts)
        for t in range(j, stop):
            for i in kept.get(t, []):
                _, x, y, _ = parts[t][i]
                c = round(x * width / w), round(y * height / h)
                cv.circle(im, c, 3, (10, 29, 43), -1, cv.LINE_AA)
                cv.circle(
                    im,
                    c,
                    2,
                    (220, 255, 90) if (t - j) < fps / 2 else (43, 210, 255),
                    -1,
                    cv.LINE_AA,
                )
        cv.putText(
            im,
            pp(args.start + j / fps),
            (12, 25),
            cv.FONT_HERSHEY_DUPLEX,
            0.62,
            (20, 24, 30),
            4,
            cv.LINE_AA,
        )
        cv.putText(
            im,
            pp(args.start + j / fps),
            (12, 25),
            cv.FONT_HERSHEY_DUPLEX,
            0.62,
            (240, 246, 250),
            1,
            cv.LINE_AA,
        )
    for k in range(0, len(idx), 8):
        batch = [thumbs[i] for i in idx[k : k + 8]]
        if len(batch) % 2:
            batch.append(np.zeros_like(batch[0]))
        jpeg(
            dst / f"overview-{1 + k // 8:02}.jpg",
            np.vstack([np.hstack(batch[t : t + 2]) for t in range(0, len(batch), 2)]),
        )
    save(
        dst / "sample.json",
        {
            "size": [w, h],
            "start": args.start,
            "fps": fps,
            "samples": len(parts),
            "motion_candidates": sum(map(len, kept.values())),
            "verified": False,
        },
    )
    say(
        f"{w}x{h}  {len(parts)} 帧，{len(kept)} 帧有连续移动候选，查看 overview 和原帧后再选择坐标。"
    )


if __name__ == "__main__":
    main()
