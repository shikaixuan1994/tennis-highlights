"""Render one compact action and speed badge for each reviewed stroke."""

import math

from PIL import Image

from landing import SPEED_BADGE_SIZE, TEAM_COLORS, calibration_for, draw_speed_badge, planar_average_kmh


def prepare_shots(config, cut, start, stop, fps, frames):
    if "shots" not in cut:
        return None
    locate = calibration_for(config, cut)
    shots = {}
    previous_time = start
    for shot in cut["shots"]:
        hit = shot["hit"]
        second = hit["time"]
        team, action = shot["team"], shot["action"]
        if type(second) not in (int, float) or not previous_time <= second < stop:
            raise ValueError("Shot contact times must be ordered within the cut.")
        if type(team) is not int or team not in (1, 2):
            raise ValueError("Set the team of the player who hit the shot.")
        if not isinstance(action, str) or not action.strip():
            raise ValueError("Provide a shot label, or write 未辨 for an unclear action.")

        end = shot.get("end")
        speed = None
        if end is not None:
            end_time = end["time"]
            if type(end_time) not in (int, float) or not second < end_time < stop:
                raise ValueError("Shot speed needs an endpoint after contact and within the cut.")
            speed = planar_average_kmh(hit, end, locate)
        frame = min(frames-1, math.ceil((second-start)*fps - 1e-9))
        if frame in shots:
            raise ValueError("Two shots cannot start on the same output frame.")
        shots[frame] = action, team, speed
        previous_time = second
    return shots or None


def shots_timeline(config, shots, fps, directory, index):
    entries = ["ffconcat version 1.0"]
    for part, frame in enumerate(sorted(set(shots) | {0})):
        png = directory / f"shots-{index:04}-{part:03}.png"
        if frame in shots:
            action, team, speed = shots[frame]
            draw_speed_badge(config, speed, png, action, TEAM_COLORS[team-1])
        else:
            Image.new("RGBA", SPEED_BADGE_SIZE).save(png)
        if part:
            entries.append(f"duration {float((frame-previous_frame)/fps):.12f}")
        entries.extend((f"file '{png.name}'", f"option framerate {fps}"))
        previous_frame = frame
    path = directory / f"shots-{index:04}.ffconcat"
    path.write_text("\n".join(entries) + "\n")
    return path
