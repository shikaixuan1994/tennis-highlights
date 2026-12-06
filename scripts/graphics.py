"""Draw the cover and scoreboard from the same match metadata."""
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (1600, 1200)
NAVY = "#0a1728"
PANEL = "#162940"
LINE = "#435673"
LIME = "#e3fb69"
WHITE = "#f6faff"
MUTED = "#b5c8dc"

FONT_CANDIDATES = (
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
)


def font_for(config):
    if config.get("font"):
        return config["font"]
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return path
    raise SystemExit("Set the manifest's font to an installed CJK TTF, OTF or TTC.")


@lru_cache(maxsize=64)
def font(path, size, bold=False):
    index = 2 if bold and Path(path).name == "Hiragino Sans GB.ttc" else 0
    return ImageFont.truetype(path, size, index=index)


def text(draw, xy, value, path, size, fill=WHITE, *, anchor="lm", width=None, bold=True):
    face = font(path, size, bold)
    if width:
        actual = draw.textlength(str(value), font=face)
        if actual > width:
            face = font(path, max(1, int(size * width / actual)), bold)
    draw.text(xy, str(value), font=face, fill=fill, anchor=anchor)


def dot(draw, x, y, color, size=9):
    box = (x - size, y - size, x + size, y + size)
    draw.ellipse(box, fill="#17212d" if color == "white-cap" else color)
    if color == "white-cap":
        draw.pieslice(box, 180, 360, fill=WHITE)
    draw.ellipse(box, outline="#c2d1df", width=2)


def team(draw, roster, x, y, width, font_path, size):
    step = width // len(roster)
    for index, player in enumerate(roster):
        left = x + index * step
        dot(draw, left + 10, y, player.get("color", WHITE))
        text(draw, (left + 30, y), player["name"], font_path, size, width=step - 54)
        if index + 1 < len(roster):
            text(draw, (left + step - 10, y), "/", font_path, size - 5, MUTED, anchor="rm")


def metadata(config):
    return "   /   ".join(str(config[key]) for key in ("date", "venue") if config.get(key))


def scoreboard(config, set_no, output):
    path = font_for(config)
    im = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 0, 1599, 149), fill=NAVY)
    draw.rectangle((0, 1050, 1599, 1199), fill=NAVY)
    draw.line((0, 149, 1599, 149), fill=LINE, width=2)
    draw.line((0, 1050, 1599, 1050), fill=LINE, width=2)
    draw.rounded_rectangle((53, 38, 63, 107), radius=4, fill=LIME)
    name = "  ".join(filter(None, (config.get("series"), config["title"])))
    text(draw, (83, 60), name, path, 44, width=700)
    text(draw, (85, 111), metadata(config), path, 25, MUTED, width=690, bold=False)

    item = config["sets"][set_no - 1]
    scores = item["games"]
    draw.rounded_rectangle((808, 13, 1547, 136), radius=17, fill=PANEL, outline=LINE, width=2)
    draw.rounded_rectangle((818, 21, 1002, 128), radius=12, fill="#21344b")
    label = "赛果" if len(config["sets"]) == 1 else f"第 {set_no} 盘"
    extra = item.get("tiebreak")
    if extra:
        text(draw, (910, 52), label, path, 25, anchor="mm")
        text(draw, (910, 98), f"抢七 {extra[0]}:{extra[1]}", path, 22, MUTED, anchor="mm")
    else:
        text(draw, (910, 75), label, path, 27, anchor="mm")
    for row, y in enumerate((46, 103)):
        winner = scores[row] > scores[1 - row]
        if winner:
            draw.rounded_rectangle((1013, y - 24, 1539, y + 24), radius=10, fill="#253a42")
            draw.rounded_rectangle((1370, y - 15, 1447, y + 15), radius=8, fill=LIME)
            text(draw, (1409, y), "获胜", path, 21, NAVY, anchor="mm")
        team(draw, config["teams"][row], 1024, y, 335, path, 30)
        text(draw, (1493, y), scores[row], path, 41, LIME if winner else WHITE, anchor="mm")
    draw.line((1018, 75, 1527, 75), fill=LINE)
    im.save(output)


def cover_image(im, crop):
    w, h = im.size
    zoom = float(crop.get("zoom", 1))
    horizontal, vertical = crop.get("position", [0.5, 0.5])
    if zoom < 1 or not (0 <= horizontal <= 1 and 0 <= vertical <= 1):
        raise ValueError("Cover zoom must be at least one and crop position must be within [0, 1].")
    crop_w = min(w, h * 4 / 3) / zoom
    crop_h = crop_w * 3 / 4
    left, top = (w - crop_w) * horizontal, (h - crop_h) * vertical
    return im.resize(SIZE, Image.Resampling.LANCZOS, box=(left, top, left + crop_w, top + crop_h))


def cover(config, photo, output):
    path = font_for(config)
    base = cover_image(photo.convert("RGB"), config["cover"]).convert("RGBA")
    shade = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(shade)
    for y in range(SIZE[1]):
        opacity = max(0, 210 * (1 - y / 630), 190 * (y - 730) / 470)
        draw.line((0, y, SIZE[0], y), fill=(6, 15, 30, round(opacity)))
    base = Image.alpha_composite(base, shade)
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle((69, 83, 79, 126), radius=5, fill=LIME)
    text(draw, (103, 105), metadata(config), path, 36, LIME, width=1400)
    if config.get("series"):
        text(draw, (66, 197), config["series"], path, 118, width=1468)
    text(draw, (66, 314 if config.get("series") else 232), config["title"], path, 115, LIME, width=1468)

    results = config["sets"]
    draw.rounded_rectangle((68, 943, 1532, 1135), radius=22, fill=NAVY, outline=LINE, width=2)
    draw.rounded_rectangle((83, 958, 392, 1120), radius=16, fill=LIME)
    text(draw, (106, 997), "赛果", path, 33, NAVY)
    if len(results) == 1:
        scores = results[0]["games"]
        side = 0 if scores[0] > scores[1] else 1
        winners = " / ".join(player["name"] for player in config["teams"][side])
        text(draw, (106, 1070), f"{winners} 获胜" if scores[0] != scores[1] else "平局", path, 38, NAVY, width=260)
    else:
        first_wins = sum(item["games"][0] > item["games"][1] for item in results)
        second_wins = sum(item["games"][1] > item["games"][0] for item in results)
        label = "各胜一盘" if first_wins == second_wins == 1 else f"盘数 {first_wins}:{second_wins}"
        text(draw, (106, 1070), label, path, 44, NAVY, width=260)
    names_width = 530 if len(results) > 1 else 640
    for row, y in enumerate((1013, 1087)):
        team(draw, config["teams"][row], 421, y, names_width, path, 41)
    draw.line((421, 1050, 1500, 1050), fill=LINE, width=2)
    columns = 525 / len(results) if len(results) > 1 else 1
    for index, item in enumerate(results):
        x = round(970 + columns * (index + 0.5)) if len(results) > 1 else 1416
        extra = item.get("tiebreak")
        title = f"第 {index + 1} 盘" if len(results) > 1 else ""
        if extra:
            title = " · ".join(filter(None, (title, f"抢七 {extra[0]}:{extra[1]}")))
        if title:
            text(draw, (x, 968), title, path, 23, MUTED, anchor="mm", width=int(columns - 14) if len(results) > 1 else 180)
        for row, y in enumerate((1013, 1087)):
            score = item["games"][row]
            winner = score > item["games"][1 - row]
            text(draw, (x, y), score, path, 59, LIME if winner else WHITE, anchor="mm", width=100)
            if winner and len(results) > 1 and columns >= 85:
                text(draw, (x + min(55, columns * 0.34), y), "胜", path, 24, LIME, anchor="mm")
    base.convert("RGB").save(output, quality=94, subsampling=0)
