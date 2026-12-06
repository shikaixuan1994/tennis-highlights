from pathlib import Path
import os
import shutil
import subprocess


def ffmpeg_path():
    explicit = os.environ.get("FFMPEG")
    if explicit:
        return explicit
    installed = shutil.which("ffmpeg")
    if installed:
        return installed
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
    except ImportError as error:
        raise SystemExit("Install FFmpeg or set FFMPEG to its executable.") from error
    return get_ffmpeg_exe()


def ffmpeg(args, *, capture=False):
    return subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", *map(str, args)],
        check=True, stdout=subprocess.PIPE if capture else None,
    ).stdout


def local_path(value, manifest):
    path = Path(value).expanduser()
    return (manifest.parent / path).resolve()


def extract_frame(source, time, *, width=None):
    filters = ["setsar=1"]
    if width:
        filters.insert(0, f"scale={width}:-2")
    return ffmpeg(
        ["-ss", time, "-i", source, "-map", "0:v:0", "-frames:v", 1,
         "-vf", ",".join(filters), "-threads", 1, "-c:v", "png", "-f", "image2pipe", "-"],
        capture=True,
    )
