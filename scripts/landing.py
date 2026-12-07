"""Project reviewed bounces onto the court plane and render an animated inset."""

from collections import defaultdict
import math

from PIL import Image, ImageDraw

from graphics import MUTED, WHITE, font_for, text

# Normalized coordinates use the outer doubles court in both match formats.
COURT_LENGTH_M = 23.77
DOUBLES_WIDTH_M = 10.97
SINGLES_WIDTH_M = 8.23
SERVICE_DEPTH_M = 6.40
SINGLES_INSET = (DOUBLES_WIDTH_M - SINGLES_WIDTH_M) / (2 * DOUBLES_WIDTH_M)
TEAM_COLORS = ("#4ee6f2", "#ffba62")
PANEL_SIZE = (236, 420)
SPEED_BADGE_SIZE = (236, 98)
PANEL_POSITION = (1338, 24)
COURT_WIDTH_PX = 120
COURT_HEIGHT_PX = COURT_WIDTH_PX * COURT_LENGTH_M / DOUBLES_WIDTH_M
COURT_LEFT = (PANEL_SIZE[0] - COURT_WIDTH_PX) / 2
COURT_TOP = 71


def coordinate(value):
    if (not isinstance(value, list) or len(value) != 2
            or any(type(n) not in (int, float) or not math.isfinite(n) for n in value)):
        raise ValueError("Provide a pair of finite coordinates.")
    return value


def projection(calibration):
    corners = calibration
    inset = 0
    if isinstance(calibration, dict):
        if calibration.get("lines") not in ("singles", "doubles"):
            raise ValueError("Calibration lines must be singles or doubles.")
        corners = calibration.get("corners")
        inset = SINGLES_INSET if calibration["lines"] == "singles" else 0
    if not isinstance(corners, list) or len(corners) != 4:
        raise ValueError("Calibration needs four corners of the designated court lines.")
    points = [coordinate(pair) for pair in corners]
    if any(not 0 <= n <= 1 for pair in points for n in pair):
        raise ValueError("Normalize the image coordinates to its width and height.")
    turns = []
    for index, (x, y) in enumerate(points):
        bx, by = points[(index + 1) % 4]
        cx, cy = points[(index + 2) % 4]
        turns.append((bx - x) * (cy - by) - (by - y) * (cx - bx))
    if min(turns) <= 1e-8:
        raise ValueError("Mark a convex court in far-left, far-right, near-right, near-left order.")

    rows = []
    court = ((inset, 0), (1-inset, 0), (1-inset, 1), (inset, 1))
    for (x, y), (u, v) in zip(points, court):
        rows.extend(([x, y, 1, 0, 0, 0, -u*x, -u*y, u],
                     [0, 0, 0, x, y, 1, -v*x, -v*y, v]))
    for col in range(8):
        pivot = max(range(col, 8), key=lambda index: abs(rows[index][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        scale = rows[col][col]
        if abs(scale) < 1e-10:
            raise ValueError("Court calibration is degenerate.")
        rows[col] = [n / scale for n in rows[col]]
        for index, row in enumerate(rows):
            if index != col:
                rows[index] = [n - row[col] * p for n, p in zip(row, rows[col])]
    a, b, c, d, e, f, g, h = (row[-1] for row in rows)

    def locate(point):
        x, y = coordinate(point)
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("Image landing coordinates must be between 0 and 1.")
        scale = g*x + h*y + 1
        if abs(scale) < 1e-10:
            raise ValueError("Landing cannot be mapped to the court plane.")
        return (a*x + b*y + c) / scale, (d*x + e*y + f) / scale

    return locate


def court_location(event, locate):
    if "court" in event and "image" not in event:
        return coordinate(event["court"])
    if "image" in event and "court" not in event and locate is not None:
        return locate(event["image"])
    raise ValueError("Use court coordinates, or image coordinates with a calibration.")


def calibration_for(config, cut):
    name = cut.get("court_calibration")
    if name is not None:
        return projection(config.get("court_calibrations", {}).get(name))
    return None


def serve_speed_for(config, cut, start, stop):
    if "serve_speed" not in cut and not config.get("show_serve_speed"):
        return None
    serve = cut.get("serve_speed")
    if serve is None:
        return 0, None

    hit = serve["hit"]
    end = serve["end"]
    hit_time, end_time = hit["time"], end["time"]
    if (type(hit_time) not in (int, float) or type(end_time) not in (int, float)
            or not start <= hit_time < end_time < stop):
        raise ValueError("Serve speed needs ordered hit and end times inside the cut.")
    locate = calibration_for(config, cut)
    return hit_time-start, planar_average_kmh(hit, end, locate)


def planar_average_kmh(hit, end, locate):
    x1, y1 = court_location(hit, locate)
    x2, y2 = court_location(end, locate)
    distance = math.hypot((x2-x1)*DOUBLES_WIDTH_M, (y2-y1)*COURT_LENGTH_M)
    speed = distance * 3.6 / (end["time"]-hit["time"])
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Verify the speed anchors and timing.")
    return max(5, round(speed/5)*5)

def draw_speed_badge(config, kmh, output, label="发球均速", color=WHITE):
    image = Image.new("RGBA", SPEED_BADGE_SIZE)
    draw = ImageDraw.Draw(image)
    path = font_for(config)
    draw.rounded_rectangle((2, 1, 233, 96), radius=13, fill=(10, 23, 37, 247),
                           outline="#59778a", width=2)
    draw.ellipse((17, 17, 26, 26), fill=color)
    text(draw, (35, 23), label, path, 25, color, width=182)
    draw.line((16, 43, 220, 43), fill="#34495c")
    reading = f"≈{kmh}" if kmh is not None else "—"
    text(draw, (16, 68), reading, path, 39)
    text(draw, (220, 73), "km/h", path, 20, MUTED, anchor="rm")
    image.save(output)


def events_for(config, cut, start, stop, fps, frames):
    """Return None if omitted, or frame-indexed groups for an analyzed rally."""
    if "landings" not in cut:
        return None
    if not isinstance(cut["landings"], list):
        raise ValueError("landings must be a list.")
    locate = calibration_for(config, cut)
    events = defaultdict(list)
    last_time = start
    for event in cut["landings"]:
        second = event["time"]
        if type(second) not in (int, float) or not last_time <= second < stop:
            raise ValueError("Landing times must be sorted and inside the cut's source range.")
        last_time = second
        frame = min(frames - 1, math.ceil((second - start) * fps - 1e-9))
        flags = {name: event.get(name, False)
                 for name in ("estimated", "unverified", "no_bounce", "net_fault")}
        if any(type(flag) is not bool for flag in flags.values()) or sum(flags.values()) > 1:
            raise ValueError("Choose at most one of estimated, unverified, no_bounce or net_fault.")
        status = next((name for name, enabled in flags.items() if enabled), None)
        if status in ("unverified", "no_bounce", "net_fault"):
            if "image" in event or "court" in event:
                raise ValueError("A stroke without a locatable bounce cannot have a plotted location.")
            events[frame].append(status)
            continue
        team = event.get("team")
        if type(team) is not int or team not in (1, 2):
            raise ValueError("Set team to the 1-based index of the side that hit the ball.")
        x, y = court_location(event, locate)
        if not (-.22 <= x <= 1.22 and -.10 <= y <= 1.10):
            raise ValueError("Bounce is beyond the map margin. Verify the calibration or omit it.")
        events[frame].append((team, x, y, status == "estimated"))
    return dict(events)


def draw_panel(config, points, absent, latest):
    image = Image.new("RGBA", PANEL_SIZE)
    draw = ImageDraw.Draw(image)
    path = font_for(config)
    draw.rounded_rectangle((2, 2, 233, 418), radius=20, fill=(10, 23, 37, 247),
                           outline="#3d5267", width=2)
    draw.line((16, 43, 220, 43), fill="#34495c")
    for x, roster, color in zip((14, 122), config["teams"], TEAM_COLORS):
        draw.ellipse((x, 18, x+9, 27), fill=color)
        label = " / ".join(player["name"] for player in roster)
        text(draw, (x+16, 23), label, path, 18, color, width=88)

    left, top = COURT_LEFT, COURT_TOP
    width, length = COURT_WIDTH_PX, COURT_HEIGHT_PX
    right, bottom = left+width, top+length
    net = top+length/2
    lane = width * SINGLES_INSET
    service = width * SERVICE_DEPTH_M / DOUBLES_WIDTH_M
    center = left+width/2
    draw.rounded_rectangle((33, 48, 203, 355), radius=13, fill="#102434")
    draw.rectangle((left, top, right, net), fill="#214557")
    draw.rectangle((left, net, right, bottom), fill="#1b374a")
    draw.rectangle((left, top, right, bottom), outline="#d1e4eb", width=2)
    for x in (left+lane, right-lane):
        draw.line((x, top, x, bottom), fill="#9fbac8", width=1)
    for y in (net-service, net+service):
        draw.line((left+lane, y, right-lane, y), fill="#bdcfd9", width=1)
    draw.line((center, net-service, center, net+service), fill="#bdcfd9", width=1)
    draw.line((left-6, net, right+6, net), fill="#e1edf0", width=2)
    for y, sign in ((top, 1), (bottom, -1)):
        draw.line((center, y, center, y+5*sign), fill="#d1e4eb", width=2)
    text(draw, (19, (top+net)/2), "远", path, 14, MUTED, anchor="mm")
    text(draw, (19, (net+bottom)/2), "近", path, 14, MUTED, anchor="mm")

    for index, (team, x, y, estimated) in enumerate(points):
        px, py = left+x*width, top+y*length
        color = TEAM_COLORS[team-1]
        radius = 8 if estimated else 7
        if isinstance(latest, tuple) and index == len(points)-1:
            draw.ellipse((px-13, py-13, px+13, py+13), outline=WHITE, width=3)
        box = (px-radius, py-radius, px+radius, py+radius)
        if estimated:
            draw.ellipse(box, fill="#142a3b", outline=color, width=2)
        else:
            draw.ellipse(box, fill=color, outline="#0a1828")

    draw.ellipse((19, 369, 27, 377), fill=MUTED)
    text(draw, (33, 373), "确认", path, 14, MUTED)
    draw.ellipse((80, 369, 88, 377), outline=MUTED, width=2)
    text(draw, (94, 373), "估算", path, 14, MUTED)
    text(draw, (219, 373), f"{len(points)} 点", path, 15, anchor="rm")
    draw.line((16, 388, 220, 388), fill="#34495c")
    status = {"net_fault": "下网", "no_bounce": "未触地", "unverified": "未定位"}
    if isinstance(latest, tuple):
        latest_status = "估算落点" if latest[3] else "确认落点"
    else:
        latest_status = status.get(latest, "暂无落点")
    text(draw, (16, 402), latest_status, path, 15, WHITE)
    text(draw, (219, 402), f"{len(points) + absent} 拍", path, 15, MUTED, anchor="rm")
    return image

def panel_timeline(config, events, fps, directory, index):
    points = []
    absent = 0
    prefix = f"landing-{index:04}"
    entries = ["ffconcat version 1.0"]
    for part, frame in enumerate(sorted(set(events) | {0})):
        current = events.get(frame, [])
        locations = [point for point in current if isinstance(point, tuple)]
        points.extend(locations)
        absent += len(current) - len(locations)
        image = directory / f"{prefix}-{part:03}.png"
        draw_panel(config, points, absent, current[-1] if current else None).save(image)
        # Each duration belongs to the previous image. A single final image is held by overlay.
        if part:
            entries.append(f"duration {float((frame-previous_frame)/fps):.12f}")
        entries.extend((f"file '{image.name}'", f"option framerate {fps}"))
        previous_frame = frame
    timeline = directory / f"{prefix}.ffconcat"
    timeline.write_text("\n".join(entries) + "\n")
    return timeline
