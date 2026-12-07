#!/usr/bin/env python3
"""Render a manually reviewed tennis cut list into a 16:9 video and a 4:3 cover."""
import argparse
from fractions import Fraction
from io import BytesIO
import json
import math
import os
from pathlib import Path
import tempfile

from PIL import Image, ImageOps

from graphics import cover, scoreboard
from landing import PANEL_POSITION, PANEL_SIZE, draw_speed_badge, events_for, panel_timeline, serve_speed_for
from media import extract_frame, ffmpeg, local_path
from shots import prepare_shots, shots_timeline


def score_pair(value):
    return isinstance(value, list) and len(value) == 2 and all(type(n) is int and n >= 0 for n in value)


def prepare(manifest, art_only):
    config = json.loads(manifest.read_text())
    if not config["title"]:
        raise ValueError("Provide the published event title.")
    if config.get("font"):
        config["font"] = str(local_path(config["font"], manifest))
    if len(config["teams"]) != 2 or any(
        len(roster) not in (1, 2) or any(not player["name"] for player in roster)
        for roster in config["teams"]
    ):
        raise ValueError("Provide two teams with one or two named players per team.")
    if not config["sets"] or any(
        not score_pair(item["games"]) or ("tiebreak" in item and not score_pair(item["tiebreak"]))
        for item in config["sets"]
    ):
        raise ValueError("Provide confirmed game scores and any confirmed tiebreak scores as team-order pairs.")

    fps = Fraction(str(config.get("fps", "60000/1001")))
    hold = float(config.get("cover_seconds", 0.5))
    if fps <= 0 or not math.isfinite(hold) or hold <= 0:
        raise ValueError("Frame rate and cover duration must be positive.")
    clips = []
    previous_set = 0
    for cut in ([] if art_only else config.get("cuts", [])):
        start, stop = float(cut["start"]), float(cut["end"])
        set_no = cut.get("set", 1)
        roll = float(cut.get("roll", 0))
        if not (math.isfinite(start) and math.isfinite(stop) and 0 <= start < stop):
            raise ValueError(f"Invalid source range for cut {len(clips) + 1}.")
        if type(set_no) is not int or not (max(1, previous_set) <= set_no <= len(config["sets"])):
            raise ValueError("Set numbers must follow the configured set order.")
        if not math.isfinite(roll):
            raise ValueError("Roll must be a finite number of degrees.")
        frames = round(stop * fps) - round(start * fps)
        if frames < 1:
            raise ValueError("Every cut must contain at least one output frame.")
        source = local_path(cut["source"], manifest)
        if not source.is_file():
            raise ValueError(f"Missing video: {source}")
        events = events_for(config, cut, start, stop, fps, frames)
        shots = prepare_shots(config, cut, start, stop, fps, frames)
        serve_speed = serve_speed_for(config, cut, start, stop) if shots is None else None
        clips.append((source, start, frames, set_no, roll, cut.get("silent", False), events, serve_speed, shots))
        previous_set = set_no
    if not art_only and not clips:
        raise ValueError("Provide reviewed cuts before rendering the video.")
    return config, fps, max(1, round(hold * fps)), clips


def rotate_filter(degrees):
    if not degrees:
        return []
    theta = math.radians(degrees)
    zoom = abs(math.cos(theta)) + abs(math.sin(theta)) * 16 / 9 + .004
    return [
        f"rotate={theta:.10f}:fillcolor=black",
        f"scale={2 * math.ceil(1600 * zoom / 2)}:{2 * math.ceil(900 * zoom / 2)}",
        "crop=1600:900",
    ]


def photo_from(config, manifest):
    source = config["cover"]
    if "image" in source:
        with Image.open(local_path(source["image"], manifest)) as image:
            return ImageOps.exif_transpose(image).convert("RGB")
    path = local_path(source["source"], manifest)
    roll = float(source.get("roll", 0))
    if roll:
        filters = ["scale=1600:900:force_original_aspect_ratio=decrease:force_divisible_by=2",
                   "pad=1600:900:(ow-iw)/2:(oh-ih)/2", *rotate_filter(roll)]
        raw = ffmpeg(["-ss", source["time"], "-i", path, "-map", "0:v:0", "-frames:v", 1,
                      "-vf", ",".join(filters), "-threads", 1, "-c:v", "png", "-f", "image2pipe", "-"],
                     capture=True)
    else:
        raw = extract_frame(path, source["time"])
    if not raw:
        raise ValueError("No visible frame at the cover time.")
    return Image.open(BytesIO(raw)).convert("RGB")


def encoding_options(codec, fps):
    quality = ["-preset", "fast", "-crf", "18"] if codec == "libx264" else ["-b:v", "11M", "-allow_sw", "0"]
    return [
        "-c:v", codec, *quality, "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-video_track_timescale", str(fps.numerator), "-color_primaries", "bt709",
        "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", "-fps_mode", "cfr",
    ]


def write_part(config, directory, index, clip, fps, encoding):
    source, start, frames, set_no, roll, silent, events, serve_speed, shots = clip
    duration = f"{float(frames / fps):.9f}"
    image = directory / f"set-{set_no}.png"
    inputs = ["-ss", f"{start:.9f}", "-i", source, "-i", image]
    audio = "0:a:0"
    if silent:
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio = "2:a:0"

    filters = [
        f"fps={fps}:start_time=0", "scale=1600:900:force_original_aspect_ratio=decrease:force_divisible_by=2:out_range=tv:out_color_matrix=bt709",
        "pad=1600:900:(ow-iw)/2:(oh-ih)/2", *rotate_filter(roll),
        "setsar=1",
    ]
    graph = f"[0:v]{','.join(filters)}[court];[court][1:v]overlay=0:0:repeatlast=1"
    next_input = 3 if silent else 2
    x, y = PANEL_POSITION
    if events is not None:
        timeline = panel_timeline(config, events, fps, directory, index)
        inputs += ["-f", "concat", "-safe", "0", "-i", timeline]
        graph += f"[score];[score][{next_input}:v]overlay={x}:{y}:repeatlast=1"
        next_input += 1
        y += PANEL_SIZE[1] + 8
    if shots is not None:
        timeline = shots_timeline(config, shots, fps, directory, index)
        inputs += ["-f", "concat", "-safe", "0", "-i", timeline]
        graph += f"[annotated];[annotated][{next_input}:v]overlay={x}:{y}:repeatlast=1"
    if serve_speed is not None:
        offset, kmh = serve_speed
        badge = directory / f"serve-{index:04}.png"
        draw_speed_badge(config, kmh, badge)
        inputs += ["-i", badge]
        graph += (f"[annotated];[annotated][{next_input}:v]overlay={x}:{y}:repeatlast=1:"
                  f"enable='gte(t,{offset:.9f})*lt(t,{offset+2:.9f})'")
    graph += "[out]"
    path = directory / f"part-{index:04}.mov"
    ffmpeg([
        *inputs, "-filter_complex_threads", 2, "-filter_complex", graph, "-map", "[out]", "-map", audio,
        "-t", duration, "-af", "apad", "-c:a", "pcm_s16le", "-ar", 48000, "-ac", 2,
        *encoding, path,
    ])
    return path, duration


def render(config, fps, cover_frames, clips, directory, poster, staged_video, codec):
    encoding = encoding_options(codec, fps)
    opening = directory / "part-0000.mov"
    hold = f"{float(cover_frames / fps):.9f}"
    ffmpeg([
        "-framerate", fps, "-loop", 1, "-i", poster,
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", hold,
        "-map", "0:v:0", "-map", "1:a:0", "-vf", "scale=1200:900:out_range=tv:out_color_matrix=bt709,"
        "pad=1600:900:200:0:color=0x0a1728,format=yuv420p,setsar=1",
        "-c:a", "pcm_s16le", "-ar", 48000, "-ac", 2, *encoding, opening,
    ])
    for set_no in range(1, len(config["sets"]) + 1):
        scoreboard(config, set_no, directory / f"set-{set_no}.png")
    parts = [(opening, hold)]
    for index, clip in enumerate(clips, 1):
        print(f"Rendering cut {index}/{len(clips)}", flush=True)
        parts.append(write_part(config, directory, index, clip, fps, encoding))
    timeline = directory / "timeline.ffconcat"
    timeline.write_text("ffconcat version 1.0\n" + "".join(
        f"file '{path.name}'\nduration {duration}\n" for path, duration in parts
    ))
    title = " ".join(filter(None, (config.get("series"), config["title"])))
    ffmpeg([
        "-f", "concat", "-safe", 1, "-i", timeline, "-map", "0:v:0", "-map", "0:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-af", "aresample=48000:async=1:first_pts=0",
        "-movflags", "+faststart", "-metadata", f"title={title}", staged_video,
    ])
    ffmpeg(["-xerror", "-i", staged_video, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("video", type=Path, help="Destination MP4; preview artwork uses the same stem.")
    parser.add_argument("--art-only", action="store_true", help="Generate the cover and scoreboard PNGs without rendering video.")
    parser.add_argument("--encoder", choices=("libx264", "h264_videotoolbox"), default="libx264")
    args = parser.parse_args()
    video = args.video.expanduser().resolve()
    poster = video.with_suffix(".jpg")
    if video.suffix.lower() != ".mp4":
        parser.error("Use an MP4 destination.")
    if not video.parent.is_dir():
        parser.error("Create the destination directory first.")
    config, fps, frames, clips = prepare(args.manifest.expanduser().resolve(), args.art_only)
    boards = [video.with_name(f"{video.stem}-set-{number}.png") for number in range(1, len(config["sets"]) + 1)]
    outputs = [poster, *boards] if args.art_only else [video, poster]
    if any(path.exists() for path in outputs):
        parser.error("Choose a new output name (an output already exists).")

    with tempfile.TemporaryDirectory(prefix="tennis-render-", dir=video.parent) as temp_path:
        directory = Path(temp_path)
        staged_poster = directory / "cover.jpg"
        cover(config, photo_from(config, args.manifest.expanduser().resolve()), staged_poster)
        if args.art_only:
            for number, board in enumerate(boards, 1):
                staged_board = directory / f"set-{number}.png"
                scoreboard(config, number, staged_board)
                os.link(staged_board, board)
            os.link(staged_poster, poster)
        else:
            staged_video = directory / "reel.mp4"
            render(config, fps, frames, clips, directory, staged_poster, staged_video, args.encoder)
            os.link(staged_video, video)
            os.link(staged_poster, poster)
    for path in outputs:
        print(path)


if __name__ == "__main__":
    main()
