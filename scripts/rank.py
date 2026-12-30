"""Review gates, deduplication and stable ranking. Does not decide balls by projection."""

from __future__ import annotations

import argparse
import copy
import html
import re
from pathlib import Path

import numpy as np
from geometry import ready, vec
from local_media import check, file, folder, load, meta, nval, save, say, viewbox


def roster(r):
    return [n for team in r.get("teams", []) for n in team]


def validtext(x):
    return isinstance(x, str) and bool(x.strip())


def shots_ok(r):
    duration = r["end"] - r["start"]
    shots = r.get("shots") or []
    teams = r["teams"]
    for i, s in enumerate(shots):
        nxt = shots[i + 1]["t"] if i + 1 < len(shots) else duration
        t = nval(s["t"], "hit time")
        check(0 <= t < nxt and t <= r["decision"] + 0.001, "拍序、死球后送球或触拍时间有误")
        check(validtext(s.get("action")), "动作不明可用未辨")
        if s.get("player"):
            check(s["player"] in roster(r), "逐拍球员不在阵容中")
            if not s.get("team"):
                s["team"] = 1 if s["player"] in teams[0] else 2
            check(
                s.get("team") in (1, 2) and s["player"] in teams[s["team"] - 1],
                "逐拍击球方与阵容不符",
            )
        else:
            check(s.get("team") in (1, 2, None), "球员不明时可只填已核实的队伍")
        if "end" in s:
            check(
                t
                < nval(s["end"], "flight end")
                <= min(nxt + 0.01, r["decision"] + 0.055, duration + 0.001),
                "终点必须在下一次击球前或截击时",
            )
        z = s.get("result", "unknown")
        check(z in ("visible", "estimated", "net", "volley", "unknown"), "落点类别错误")
        if z in ("visible", "estimated"):
            check("end" in s and ("land" in s or "land_px" in s), "缺少触地时间或坐标")
        else:
            check(not ("land" in s or "land_px" in s), "未落地、下网或未定位都不应画落点")
        if "gap" in s:
            check(z != "net" and 0 <= nval(s["gap"], "gap") < 24, "净高与结果冲突")
        for k in ("hit", "to", "land"):
            if k in s:
                a, b = vec(s[k])
                check(abs(a) < 23 and -25 < b < 49, "球场坐标范围异常")
        if s.get("pixels"):
            points = [vec(q, 3) for q in s["pixels"]]
            check(
                "end" in s
                and "calibration" in r
                and len(points) >= 2
                and all(t - 0.011 <= z[0] <= s["end"] + 0.011 for z in points)
                and np.min(np.diff([z[0] for z in points])) > 0,
                "画面球影缺少标定或先后顺序不符",
            )
    ready(r)
    for n, pts in r.get("tracks", {}).items():
        check(n in roster(r), "跑位人名与阵容不符")
        prev = -1
        for pt in pts:
            check(len(pt) in (3, 4), "跑位用 [时间,横坐标,纵坐标,可选推算标记]")
            t, x, y = vec(pt[:3], 3)
            check(
                -0.001 <= t <= duration + 0.21 and t > prev and abs(x) < 25 and -25 < y < 49,
                "跑位范围或时序异常",
            )
            if len(pt) == 4:
                check(nval(pt[3], "跑位标记") in (0, 1), "跑位推算标记填 0 或 1")
            prev = t
        if pts:
            check(all(len(z) == len(pts[0]) for z in pts), "同一球员的跑位数据长度需一致")
    for s in shots:
        if s.get("result") == "volley" and "land" in s:
            raise ValueError("截击前不计落点")


def settings(config):
    check(config.get("schema") == "tennis-top-plays/1", "Expected tennis-top-plays/1")
    n = config["count"]
    check(
        type(n) == int
        and (n in (5, 10) or (1 <= n <= 10 and config.get("short_approved") is True)),
        "使用5或10，其他数量需用户明确同意",
    )
    sub = config["subject"]
    rule = config["rule"]
    stars = config.setdefault("stars", [])
    check(
        sub in ("personal", "pair", "all")
        and isinstance(stars, list)
        and len(stars) == len(set(stars)) == {"personal": 1, "pair": 2, "all": 0}[sub]
        and all(validtext(s) for s in stars),
        "主角人数与榜单类型不符",
    )
    check(
        rule
        in {
            "personal": ("impact", "winner", "won", "open"),
            "pair": ("won", "open"),
            "all": ("open",),
        }[sub],
        "榜单与得分口径冲突",
    )
    check(config.get("mode", "full") in ("full", "simple", "clean"), "Use full, simple or clean")
    for name, color in config.get("colors", {}).items():
        check(
            validtext(name) and isinstance(color, str) and re.fullmatch(r"#?[A-Fa-f0-9]{6}", color),
            "颜色使用六位 RGB 十六进制",
        )
    check(config.get("items") and isinstance(config["items"], list), "还没有素材")
    ids = [u["id"] for u in config["items"]]
    check(
        len(ids) == len(set(ids))
        and all(isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", s) for s in ids),
        "编号应唯一且仅含字母、数字、横线或下划线",
    )


def approve(row, cfg, base):
    r = copy.deepcopy(row)
    check(not r.get("exclude"), "指定排除")
    check(r.get("reviewed") is True, "需复核视频")
    check(r.get("complete") is True, "回合不完整")
    path = file(r["source"], base)
    r["source"] = str(path)
    m = meta(path)
    if r.get("court_rect"):
        check(r.get("crop_verified") is True, "先确认提取的实拍区包含整片球场和完整球路")
        viewbox(path, r["court_rect"])
    lo = nval(r["start"], "start")
    hi = nval(r["end"], "end")
    check(0 <= lo < hi <= m["duration"] + 0.04 and hi - lo >= 0.4, "检查片段范围")
    check(
        0 <= nval(r.get("key"), "key") <= nval(r.get("decision"), "decision") < hi - lo,
        "关键拍和死球用回合内秒数，片尾留余量",
    )
    check(
        (hi - lo - r["decision"] >= 0.09) or r.get("end_visible") is True,
        "片末需要可辨认的死球反应或可见落地",
    )
    check(
        all(validtext(r.get(q)) for q in ("title", "reason", "evidence", "finish")),
        "缺少标题、入选理由、结束方式或依据",
    )
    check(r.get("sound", "unknown") in ("court", "mixed", "silent", "unknown"), "音轨种类错误")
    if not m["audio"]:
        r["sound"] = "silent"
    if not r.get("sound"):
        r["sound"] = "unknown"
    if "audio_shift" in r:
        check(abs(nval(r["audio_shift"], "audio shift")) < 0.6, "音频偏移需先校准")
    teams = r["teams"]
    players = roster(r)
    check(
        isinstance(teams, list)
        and len(teams) == 2
        and len(teams[0]) == len(teams[1]) in (1, 2)
        and all(validtext(n) for n in players)
        and len(players) == len(set(players)),
        "需明确双方或给出中性代称",
    )
    used = [
        cfg["colors"][name].lstrip("#").upper() for name in players if name in cfg.get("colors", {})
    ]
    check(len(used) == len(set(used)), "同一回合中不能有两个同色球员")
    stars = cfg.get("stars", [])
    rule = cfg["rule"]
    if stars:
        side = next((k + 1 for k, t in enumerate(teams) if set(stars) <= set(t)), None)
        check(side, "指定主角没有在同一队")
        if cfg["subject"] == "pair":
            check(set(teams[side - 1]) == set(stars), "搭档不同")
    w = r.get("winner")
    check(w is None or type(w) == int and w in (1, 2), "本分归属应为1、2或null")
    check(set(r.get("contributors", [])) <= set(players), "贡献者姓名与阵容不符")
    if rule != "open":
        check(w == side, "非主角方得分或胜负待核")
    if rule == "impact" or (cfg["subject"] == "personal" and rule == "open"):
        check(stars[0] in r.get("contributors", []), "主角的关键贡献未核实")
    if r.get("direct"):
        check(w and r["direct"] in teams[w - 1], "直接制胜者与得分方不一致")
        if r.get("shots"):
            last = r["shots"][-1]
            check(
                last.get("player") == r["direct"] and last.get("result") != "net",
                "最后触球者与直接制胜不符",
            )
    if rule == "winner":
        check(r.get("direct") == stars[0], "不属于个人直接制胜")
    if r.get("shots"):
        last = r["shots"][-1]
        if last.get("result") == "net" and w:
            side_last = last.get("team") or next(
                (i + 1 for i, t in enumerate(teams) if last.get("player") in t), None
            )
            check(not side_last or w != side_last, "最后触球方下网，与本分归属冲突")
    if r.get("pin") is not None:
        check(type(r["pin"]) == int and 1 <= r["pin"] <= cfg["count"], "指定名次超出范围")
    vals = r.get("ratings")
    check(
        isinstance(vals, list)
        and len(vals) == 6
        and all(0 <= nval(u, "rating") <= 10 for u in vals),
        "需要六项0至10分的比较评分",
    )
    r["rating"] = round(float(np.dot(vals, [3, 2, 2, 1.5, 1, 0.5])), 2)
    notes = r.get("notes", [])
    check(
        all(
            isinstance(z, list)
            and len(z) == 2
            and 0 <= nval(z[0], "cue") < hi - lo
            and validtext(z[1])
            for z in notes
        ),
        "检查解说提示时间",
    )
    check([z[0] for z in notes] == sorted(z[0] for z in notes), "提示时间应递增")
    if r.get("features"):
        js = r["features"]
        check(
            isinstance(js, list)
            and 1 <= len(js) <= 3
            and all(type(z) == int and 1 <= z <= len(r["shots"]) for z in js)
            and sorted(set(js)) == js,
            "海报选一到三拍，须按时间排序",
        )
    for o in r.get("overlays", []):
        check(
            r.get("overlay_verified") is True and o["kind"] in ("map", "board", "label"),
            "替换旧字幕前要确认区域不遮球",
        )
        x, y, w, h = vec(o["rect"], 4)
        check(
            x >= 0
            and y >= 0
            and w > 0
            and h > 0
            and x + w <= 1.00001
            and y + h <= 1.00001
            and w * h <= 0.19,
            "检查旧图层覆盖范围",
        )
        check(
            0
            <= nval(o.get("start", 0), "panel start")
            < nval(o.get("end", hi - lo), "panel end")
            <= hi - lo + 0.01,
            "检查替换字幕的时间范围",
        )
    shots_ok(r)
    if cfg.get("mode", "full") == "full" and not r.get("shots"):
        check(
            validtext(r.get("analysis_limit")),
            "完整版需要逐拍复核，确实无法识别时写 analysis_limit",
        )
    if cfg.get("mode", "full") == "full" and r.get("shots"):
        check(r.get("shots_verified") is True, "已有逐拍数据仍需对时和复核")
    r["key_number"] = min(
        range(1, len(r.get("shots", [])) + 1),
        key=lambda j: abs(r["shots"][j - 1]["t"] - r["key"]),
        default=None,
    )
    if rule == "impact" and r.get("shots"):
        actors = [s.get("player") for s in r["shots"]]
        if all(actors):
            check(stars[0] in actors, "已辨认的击球人中没有主角")
    return r


def identical(r, t):
    if r.get("point_id") and r.get("point_id") == t.get("point_id"):
        return True
    if r["source"] == t["source"]:
        shared = min(r["end"], t["end"]) - max(r["start"], t["start"])
        if shared > 0.47 * min(r["end"] - r["start"], t["end"] - t["start"]):
            return True
    return False


def choose(cfg, base):
    settings(cfg)
    rejected = []
    eligible = []
    blocks = []
    required = []
    chosen = []
    n = cfg["count"]
    for row in cfg["items"]:
        try:
            r = approve(row, cfg, base)
        except (ValueError, TypeError, KeyError, IndexError, ZeroDivisionError) as e:
            rejected.append([row["id"], str(e)])
            if row.get("required") or row.get("pin") is not None:
                blocks.append(row["id"] + " 指定回合未通过复核")
            continue
        eligible.append(r)
        if r.get("required") or r.get("pin") is not None:
            required.append(r)
    if len(required) > n:
        blocks.append("必留数超过榜单容量")
    pins = [r["pin"] for r in required if r.get("pin") is not None]
    if len(pins) != len(set(pins)):
        blocks.append("指定名次冲突")
    for r in sorted(eligible, key=lambda c: (c not in required, -c["rating"], c["id"])):
        prev = next((u for u in chosen if identical(u, r)), None)
        if prev:
            rejected.append([r["id"], "与 " + prev["id"] + " 重复"])
            if r in required:
                blocks.append(r["id"] + " 与另一必留回合重复")
        else:
            chosen.append(r)
    selected = []
    rest = list(chosen)
    while rest and len(selected) < n:
        # Only break close ties with variety. Never promote unverified material.
        def value(row):
            demerit = 0.0
            for field in ("venue", "style"):
                if row.get(field) and any(t.get(field) == row[field] for t in selected):
                    demerit += 0.8
            return (int(row in required), row["rating"] - demerit, row["rating"])

        x = max(rest, key=value)
        rest.remove(x)
        selected.append(x)
    if len(selected) < n:
        blocks.append(f"需要 {n} 分，当前只有 {len(selected)} 分合格。不自动降低数量。")
    # Invalid requests still produce an audit and candidate previews. Do not reserve
    # positions for requested items that could not fit in the proposed list.
    active_pins = {item.get("pin") for item in selected}
    free = [j for j in range(1, n + 1) if j not in active_pins]
    for r in sorted(selected, key=lambda c: -c["rating"]):
        r["rank"] = r.get("pin") or free.pop(0)
    selected.sort(key=lambda c: -c["rank"])
    return selected, rest, rejected, blocks


def validate(data, base):
    settings(data)
    seen = []
    check(
        len(data["items"]) == data["count"]
        and [r.get("rank") for r in data["items"]] == list(range(data["count"], 0, -1)),
        "请先按最终顺序运行 rank.py",
    )
    for row in data["items"]:
        r = approve(row, data, base)
        check(all(not identical(r, v) for v in seen), "重复回合")
        seen.append(r)
        check(not r.get("pin") or r["pin"] == r["rank"], "锁定名次冲突")
    data["items"] = seen
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--out", required=True)
    parser.add_argument("--previews", action="store_true")
    opt = parser.parse_args()
    source = Path(opt.plan).expanduser().resolve()
    cfg = load(source)
    chosen, extras, reject, blocks = choose(cfg, source.parent)
    dst = folder(opt.out)
    save(
        dst / "audit.json",
        {
            "blocks": blocks,
            "rejected": reject,
            "proposed": [q["id"] for q in chosen],
            "alternates": [q["id"] for q in extras],
        },
    )
    parts = [
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>网球选球单</title><style>body{background:#071922;color:white;max-width:760px;margin:auto;padding:20px;font:16px/1.6 sans-serif}article{border-top:1px solid #536571;margin:20px 0;padding-top:15px}p{color:#c3d6dd}b{color:#dcfc64}video{width:100%;margin-top:12px}</style><h1>网球选球单</h1>'
    ]
    esc = html.escape
    if blocks:
        parts.append("<p>" + esc(" · ".join(blocks)) + "</p>")
    for tag, group in [("候选" if blocks else "入选", chosen), ("备选", extras[:3])]:
        if not group:
            continue
        parts.append("<h2>" + tag + "</h2>")
        for r in group:
            title = (f"#{r['rank']:02d}  " if tag == "入选" else "") + r["id"] + " · " + r["title"]
            line = " / ".join(
                filter(
                    None,
                    [
                        r.get("venue"),
                        "  vs  ".join("、".join(u) for u in r["teams"]),
                        str(len(r["shots"])) + " 拍" if r.get("shots") else "",
                        r["finish"],
                    ],
                )
            )
            parts.append(
                "<article><b>"
                + esc(title)
                + "</b><p>"
                + esc(line)
                + "</p>"
                + esc(r["reason"])
                + "<p>"
                + esc(r["evidence"])
                + "</p>"
            )
            if opt.previews:
                from discover import trim_preview

                name = r["id"] + ".mp4"
                trim_preview(r["source"], r["start"], r["end"], dst / name)
                parts.append(
                    '<video controls playsinline preload="metadata" src="' + name + '"></video>'
                )
            parts.append("</article>")
    (dst / "review.html").write_text("\n".join(parts), encoding="utf-8")
    for u in reject:
        say("  ".join(u))
    if blocks:
        raise SystemExit("\n".join(blocks))
    save(dst / "ready.json", dict(cfg, items=chosen))
    say(" ".join(f"{r['rank']}. {r['id']}" for r in chosen))


if __name__ == "__main__":
    main()
