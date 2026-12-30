"""Local native media I/O. No uploads, shell execution, URL readers, or model downloads."""

from __future__ import annotations

import functools
import json
import math
import os
import re
import shutil
import subprocess as sp
from fractions import Fraction
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import ImageFont

cv.setNumThreads(1)
VIDEOS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".mts", ".m2ts", ".avi"}
AUDIO = {".wav", ".aiff", ".aif", ".flac", ".m4a", ".mp3", ".aac", ".ogg"}
RATE = 48000


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def load(p):
    def bad(s):
        raise ValueError("Invalid JSON number " + s)

    return json.loads(Path(p).read_text(encoding="utf-8-sig"), parse_constant=bad)


def save(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)

    def convert(x):
        if isinstance(x, np.generic):
            return x.item()
        raise TypeError(type(x).__name__)

    value = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2, default=convert)
    with p.open("x", encoding="utf-8") as f:
        f.write(value + "\n")


def folder(p):
    p = Path(p).expanduser().resolve()
    check(not p.exists(), f"Choose a new output folder. Already exists: {p}")
    p.mkdir(parents=True)
    return p


def file(p, base=None, kinds=VIDEOS):
    check(
        isinstance(p, (str, Path)) and p and not re.search(r"[\x00\r\n]|^[a-zA-Z]+://", str(p)),
        "Expected a local media path",
    )
    x = Path(p).expanduser()
    if not x.is_absolute():
        x = Path(base or ".") / x
    x = x.resolve()
    check(
        x.is_file() and (kinds is None or x.suffix.lower() in kinds),
        f"Missing or unsupported local file: {x}",
    )
    return x


def inside(name, d):
    p = (Path(d) / name).resolve()
    check(Path(d).resolve() in p.parents, "Invalid relative path")
    return p


def nval(x, name):
    check(type(x) in (float, int) and math.isfinite(x), f"{name} must be finite")
    return float(x)


def pp(s):
    s = max(0, round(float(s) * 1000))
    return f"{s // 3600000:02d}:{s // 60000 % 60:02d}:{s // 1000 % 60:02d}.{s % 1000:03d}"


def rate(f):
    v = float(Fraction(str(f)))
    check(0 < v <= 360, "Invalid frame rate")
    return v


def say(s):
    print(s, flush=True)


def cache(n=600):
    return functools.lru_cache(maxsize=n)


@cache(1)
def ff():
    tool = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not tool:
        try:
            from imageio_ffmpeg import get_ffmpeg_exe

            tool = get_ffmpeg_exe()
        except ImportError as e:
            raise RuntimeError("Install FFmpeg or imageio-ffmpeg") from e
    return str(tool)


def cmd(*a, level="error"):
    return [ff(), "-hide_banner", "-nostdin", "-v", level, *map(str, a)]


def media_in(f, t=0):
    return ["-ss", f"{t:.7f}", "-threads", "3", "-protocol_whitelist", "file,pipe", "-i", str(f)]


def run(*a, get=False):
    return sp.run(cmd(*a), check=True, stdout=sp.PIPE if get else None).stdout


@cache(300)
def meta(p):
    p = file(p)
    probe = sp.run(
        cmd(*media_in(p), level="info"), stdout=sp.DEVNULL, stderr=sp.PIPE, check=False
    ).stderr.decode("utf-8", "replace")
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe)
    duration = sum(v * float(d) for v, d in zip((3600, 60, 1), m.groups())) if m else None
    fps_label = re.search(r"(\d+(?:\.\d+)?) fps\b", probe)
    info = re.search(r"Video: [^\n]*?(\d{2,5})x(\d{2,5})\b", probe)
    check(info and duration, f"No decodable video or duration in {p}")
    w, h = map(int, info.groups())
    rot = re.search(r"rotation of (-?[\d.]+)", probe)
    if rot and round(float(rot[1]) / 90) % 2:
        w, h = h, w
    fps = float(fps_label[1]) if fps_label else None
    return {"width": w, "height": h, "fps": fps, "duration": duration, "audio": "Audio: " in probe}


def viewbox(path, crop=None):
    info = meta(path)
    w, h = info["width"], info["height"]
    if not crop:
        return (0, 0, w, h)
    check(
        isinstance(crop, list)
        and len(crop) == 4
        and all(type(i) == int and i % 2 == 0 for i in crop),
        "court_rect needs 4 even integers in cropped source pixels",
    )
    x, y, a, b = crop
    check(
        x >= 0 and y >= 0 and a >= 128 and b >= 72 and x + a <= w and y + b <= h,
        "Invalid court rectangle",
    )
    return x, y, a, b


def image(path, t=0, w=800, h=None, crop=None):
    info = meta(path)
    _, _, cw, ch = viewbox(path, crop)
    h = h or round(w * ch / cw)
    t = min(max(0, t), max(0, info["duration"] - 1.6 / (info["fps"] or 24)))
    return next(stream(path, t, 1, 1, w, h, one=True, crop=crop))


def jpeg(p, im, q=94):
    raw = cv.imencode(".jpg", im, [cv.IMWRITE_JPEG_QUALITY, q])[1]
    with Path(p).open("xb") as f:
        f.write(raw)


def stream(path, t, fps, count, w, h, one=False, crop=None):
    # FFmpeg uses timestamps (also for VFR phone material). Fit the entire frame.
    filt = (
        ("" if one else f"fps={fps}:round=near,")
        + f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x071318,format=bgr24"
    )
    if crop:
        x, y, a, b = viewbox(path, crop)
        filt = f"crop={a}:{b}:{x}:{y}," + filt
    proc = sp.Popen(
        cmd(
            *media_in(path, t),
            "-an",
            "-sn",
            "-dn",
            "-map",
            "0:v:0",
            "-vf",
            filt,
            "-frames:v",
            count,
            "-threads",
            "2",
            "-f",
            "rawvideo",
            "-",
        ),
        stdout=sp.PIPE,
        bufsize=2**20,
    )
    n = 0
    try:
        for i in range(count):
            buf = proc.stdout.read(h * w * 3)
            if not buf:
                break
            check(len(buf) == w * h * 3, "Broken video frame")
            n += 1
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        proc.stdout.close()
        if n < count and proc.poll() is None:
            proc.terminate()
        status = proc.wait()
    check(
        n and (status == 0 or n < count and status == -15), f"Video decode failed at {t} in {path}"
    )


def audio(path, t, length, rate=RATE, channels=2):
    b = run(
        *media_in(path, t),
        "-t",
        f"{length:.8f}",
        "-map",
        "0:a:0",
        "-vn",
        "-sn",
        "-dn",
        "-ar",
        rate,
        "-ac",
        channels,
        "-f",
        "f32le",
        "-",
        get=True,
    )
    x = np.frombuffer(b, dtype="<f4").reshape(-1, channels)
    check(len(x) > 0 and np.isfinite(x).all(), "Invalid audio")
    return x.copy()


def font_choices():
    override = os.environ.get("TENNIS_FONT")
    if override:
        yield override, 0
    for p, i in [
        ("/System/Library/Fonts/PingFang.ttc", 11),
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
        ("C:/Windows/Fonts/msyhbd.ttc", 0),
        ("C:/Windows/Fonts/msyh.ttc", 0),
        ("C:/Windows/Fonts/simhei.ttf", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
        ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", 0),
    ]:
        yield p, i
    if shutil.which("fc-match"):
        p = sp.check_output(
            ["fc-match", "-f", "%{file}", "sans-serif:lang=zh-cn"], text=True
        ).strip()
        if p:
            yield p, 0


@cache(4)
def font_source(latin=False):
    candidates = list(font_choices())
    if latin:
        candidates = [
            ("/System/Library/Fonts/Avenir Next Condensed.ttc", 8),
            ("C:/Windows/Fonts/arialbd.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
        ] + candidates
    for path, index in candidates:
        if not Path(path).is_file():
            continue
        try:
            f = ImageFont.truetype(path, 30, index=index)
            if latin or bytes(f.getmask("网")) != bytes(f.getmask("员")):
                return path, index
        except (OSError, ValueError):
            pass
    raise RuntimeError("中文字体不可用，请用 TENNIS_FONT 指定支持简体中文的 TTF、TTC 或 OTF 路径")


@cache(200)
def font(px, latin=False):
    path, i = font_source(latin)
    return ImageFont.truetype(path, int(px), index=i)


def safe_csv(v):
    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + v
    return v
