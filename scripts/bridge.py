"""Import an existing cut manifest. Do not execute anything from an old project."""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2 as cv
import numpy as np
from discover import baseplan, draft
from local_media import check, file, inside, load, meta, nval, rate, save, say

WIDTH = 10.97
LENGTH = 23.77


def point(value):
    check(isinstance(value, list) and len(value) == 2, "Expected court coordinate pair")
    a, b = [nval(v, "coordinate") for v in value]
    return [round((a - 0.5) * WIDTH, 4), round((1.0 - b) * LENGTH, 4)]


def projector(corners):
    if not corners:
        return None
    single = isinstance(corners, dict) and corners.get("lines") == "singles"
    q = np.float32(corners["corners"] if isinstance(corners, dict) else corners)
    check(
        q.shape == (4, 2) and cv.isContourConvex(q) and cv.contourArea(q) > 0.0001,
        "Check the calibration corners",
    )
    margin = (WIDTH - 8.23) / 2 / WIDTH if single else 0
    return cv.getPerspectiveTransform(
        q, np.float32([[margin, 0], [1 - margin, 0], [1 - margin, 1], [margin, 1]])
    )


def position(d, P):
    if not d:
        return None
    if "court" in d:
        return point(d["court"])
    if P is not None and "image" in d:
        return point(cv.perspectiveTransform(np.float32([[d["image"]]]), P)[0, 0].tolist())
    return None


def score(record):
    g = record.get("games")
    if not isinstance(g, list) or len(g) != 2:
        return ""
    s = f"{g[0]}:{g[1]}"
    tie = record.get("tiebreak")
    if tie and len(tie) == 2:
        s += f" ({tie[0]}:{tie[1]})"
    if record.get("retired"):
        s += " RET"
    return s


def convert_shots(config, c, teams):
    start = c["start"]
    ref = c.get("court_calibration")
    P = projector(config.get("court_calibrations", {}).get(ref) if isinstance(ref, str) else ref)
    labels = c.get("landings") or []
    shots = c.get("shots") or []
    out = []
    for i, st in enumerate(shots):
        hit = st["hit"]
        tm = hit["time"]
        end = st.get("end") or {}
        nxt = shots[i + 1]["hit"]["time"] if i + 1 < len(shots) else c["end"]
        possible = [
            l
            for l in labels
            if tm < l["time"] < nxt + 0.0000001
            and (not l.get("team") or l.get("team") == st.get("team"))
        ]
        landing = possible[0] if len(possible) == 1 else {}
        side = st.get("team")
        person = st.get("player")
        if not person and side in (1, 2) and len(teams[side - 1]) == 1:
            person = teams[side - 1][0]
        action = st.get("action") or "未辨"
        if person:
            action = action.removeprefix(person + " ")
        d = {"t": round(tm - start, 5), "player": person or "", "team": side, "action": action}
        h = position(hit, P)
        if h:
            d["hit"] = h
        if landing:
            et = landing["time"]
            d["end"] = round(et - start, 5)
            if landing.get("net_fault"):
                d["result"] = "net"
            elif landing.get("no_bounce"):
                d["result"] = "volley"
            elif landing.get("unverified"):
                d["result"] = "unknown"
            else:
                p = position(landing, P)
                if p:
                    d.update(land=p, result="estimated" if landing.get("estimated") else "visible")
        if not landing and end.get("time") and st.get("speed_endpoint") == "first_bounce":
            pos = position(end, P)
            if pos:
                d.update(end=round(end["time"] - start, 5), land=pos, result="estimated")
        if end and d.get("result") == "volley" and abs(end["time"] - nxt) < 0.13:
            other = position(end, P)
            if other:
                d.update(to=other, end=round(nxt - start, 5))
        out.append(d)
    return out


def permitted(source, base, allowed):
    src = file(source, base)
    check(
        any(src == d or d in src.parents for d in allowed),
        f"Manifest refers to an external path. Check user-selected sources and pass --source-root if applicable: {src}",
    )
    return src


def from_legacy(path, movie, allowed, tag):
    config = load(path)
    cuts = config.get("cuts") or []
    check(
        cuts,
        "Expected a cut manifest with cuts. For a video alone use discover.py scan --kind highlights",
    )
    fps = rate(config.get("fps", "60000/1001"))
    n = max(1, round(float(config.get("cover_seconds", 0.5)) * fps))
    if movie:
        info = meta(movie)
        check(
            not info["fps"] or abs(info["fps"] - fps) < 0.02,
            "Frame rate mismatch. Use the corresponding master or rescan this video.",
        )
        expected = (n + sum(round(c["end"] * fps) - round(c["start"] * fps) for c in cuts)) / fps
        check(
            abs(expected - info["duration"]) <= max(0.065, 2.1 / fps),
            f"Timeline mismatch, expected {expected:.3f}s but movie is {info['duration']:.3f}s. Rescan instead.",
        )
    out = []
    for j, c in enumerate(cuts, 1):
        a, b = float(c["start"]), float(c["end"])
        frames = round(b * fps) - round(a * fps)
        check(b > a >= 0 and frames > 0, "Invalid source time in cut " + str(j))
        if movie:
            src = movie
            begin = n / fps
            end = (n + frames) / fps
        else:
            src = permitted(c["source"], path.parent, allowed)
            begin = a
            end = b
        idx = int(c.get("set", 1)) - 1
        sets = config.get("sets") or []
        z = sets[idx] if 0 <= idx < len(sets) else {}
        rosters = c.get("teams") or z.get("teams") or config.get("teams") or [[], []]
        teams = [[q["name"] if isinstance(q, dict) else str(q) for q in t] for t in rosters]
        d = draft(src, begin, end, f"{tag}-R{j:03}")
        d.update(
            teams=teams,
            date=config.get("date", ""),
            venue=config.get("venue", ""),
            score=score(z),
            shots=convert_shots(config, c, teams),
            sound="unknown",
            origin={"file": Path(c["source"]).name, "start": a, "end": b, "set": idx + 1},
            hint="核对实际起止、主角、得分及原有标注",
        )
        out.append(d)
        n += frames
    return out


def old_curve(z):
    if not z.get("fit") or z.get("omit") or z.get("deflect") or len(z.get("path", [])) != 9:
        return []
    x, y, a, u, v, b, k, arc, d = z["path"]
    ts = np.linspace(0.0, 1.0, 25)
    w = ts * (1.0 - ts)
    f = ts + w * k * (1.0 - 0.264 * (ts - 0.5))
    return (
        np.column_stack(
            (
                x + f * (u - x) + d * w,
                y + f * (v - y),
                a + (b - a) * ts + arc * w * (1.0 - 0.19 * (ts - 0.5)),
            )
        )
        .round(4)
        .tolist()
    )


def from_analysis(p, allowed, tag):
    # Recognize the portable data files of a prior 3D edit. Do not read Python or Swift files.
    raw = load(inside("assets/master.json", p))
    flight = load(inside("assets/design/flight.json", p))
    feet = load(inside("assets/design/players.json", p))
    out = []
    for k, s in raw.items():
        key = s.get("analysis_id")
        if key is None:
            options = [
                z
                for z, v in flight.items()
                if v
                and s.get("rank")
                and v[0].get("id", "").partition("-")[0].lstrip("0") == str(s["rank"])
            ]
            check(
                len(options) == 1,
                "Cannot safely match this project. Supply its reviewed cut list instead.",
            )
            key = options[0]
        v = flight[str(key)]
        src = permitted(s["path"], p, allowed)
        r = rate(s["rate"])
        shift = s.get("sf", 0)
        amount = s.get("n") or s["geom"][3]
        trim = s.get("in_frame", 0)
        if "in_frame" not in s and s.get("n") and abs(v[0]["f"] - v[0]["t"] * r) < 3:
            trim = round(v[0]["f"] - v[0]["t"] * r)
        check(0 <= trim < amount, "Check run-in")
        d = draft(src, (shift + trim) / r, (shift + amount) / r, f"{tag}-R{len(out) + 1:03}")
        roster = feet[str(key)]
        persons = list(roster["people"])
        halves = [persons[: len(persons) // 2], persons[len(persons) // 2 :]]
        if any(q["w"] not in halves[q["side"]] for q in v):
            halves = [[], []]
        d.update(
            teams=halves,
            sound="unknown",
            hint="从旧工程读取。重核人物、比分、死球和字幕覆盖。",
            legacy_id=k,
        )
        for q in v:
            sh = {
                "t": q["t"],
                "end": q["tb"],
                "player": q["w"],
                "team": 1 + q["side"],
                "action": q["a"],
                "result": {2: "visible", 1: "estimated", 0: "volley", -1: "net", -2: "net"}.get(
                    q["q"], "unknown"
                ),
            }
            if q.get("fit") and not q.get("omit"):
                sh["hit"] = q["h"]
            if q["q"] > 0 and q.get("l"):
                sh["land"] = q["l"]
            if q["q"] == 0 and q.get("path"):
                sh["to"] = q["path"][3:5]
            if not q.get("speed"):
                sh["omit_speed"] = True
            if q.get("netgap") is not None:
                sh["gap"] = q["netgap"]
            curve = old_curve(q)
            if curve:
                sh["xyz"] = curve
            d["shots"].append(sh)
            if q.get("hero"):
                d["key"] = q["t"]
        d["tracks"] = {
            nm: [[round(t, 4), *xy[:3]] for t, xy in zip(roster["t"], pts)]
            for nm, pts in roster["people"].items()
        }
        out.append(d)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs", nargs="+", help="cut list(s), prior draft(s) or an analysis folder"
    )
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--movie", help="use this specific earlier edit even if the source drive is offline"
    )
    parser.add_argument("--source-root", action="append", default=[])
    parser.add_argument("--count", type=int, choices=[5, 10], default=5)
    args = parser.parse_args()
    check(not args.movie or len(args.inputs) == 1, "Pair one cut list with one movie per import")
    data = baseplan(args.count)
    data["origin"] = "import"
    for i, src in enumerate(args.inputs, 1):
        p = Path(src).expanduser().resolve()
        allowed = [p if p.is_dir() else p.parent] + [
            Path(x).expanduser().resolve() for x in args.source_root
        ]
        tag = f"M{i:02}"
        if p.is_dir():
            items = from_analysis(p, allowed, tag)
        elif load(p).get("schema") == "tennis-top-plays/1":
            check(
                not args.movie,
                "This is a prior project. Do not substitute its video without synchronizing.",
            )
            items = load(p)["items"]
            for row in items:
                row["source"] = str(permitted(row["source"], p.parent, allowed))
                row["prior_id"] = row["id"]
                row["id"] = tag + "-" + row["id"]
                for field in ("rank", "pin", "required", "exclude", "rating", "selection_score"):
                    row.pop(field, None)
                row["reviewed"] = False
                if row.get("shots"):
                    row["shots_verified"] = False
        else:
            items = from_legacy(p, file(args.movie) if args.movie else None, allowed, tag)
        data["items"].extend(items)
    for r in data["items"]:
        m = meta(r["source"])
        check(
            -0.001 <= r["start"] < r["end"] <= m["duration"] + 0.08,
            r["id"] + " source duration mismatch",
        )
        if not m["audio"]:
            r["sound"] = "silent"
    save(args.out, data)
    say(
        f"{len(data['items'])} 个候选，{sum(len(r.get('shots', [])) for r in data['items'])} 条已有逐拍标签。先核对时间与归属，再选球。"
    )


if __name__ == "__main__":
    main()
