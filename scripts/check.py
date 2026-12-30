"""Verify dependencies, font, video I/O, AAC and court geometry on this machine.
This self-test reads no user video and only writes in a private temporary directory.
"""

from __future__ import annotations

import subprocess as sp
import sys
import tempfile
from pathlib import Path

if sys.version_info < (3, 9):  # noqa: UP036
    raise SystemExit("Python 3.9+ required. Use a recent Python in an isolated environment.")
try:
    import cv2
    import numpy as np
    from PIL import Image
except ImportError as e:
    raise SystemExit(
        "Missing Python dependency. Install numpy, opencv-python-headless, Pillow and imageio-ffmpeg in the active environment. "
        + str(e)
    )
from geometry import camera, footpoint
from local_media import RATE, audio, check, cmd, ff, font_source, image
from paint import PEARL, text
from render import chapters, encode, mux, verify, wavfile


def main():
    print(
        "Python",
        sys.version.split()[0],
        "NumPy",
        np.__version__,
        "OpenCV",
        cv2.__version__,
        "Pillow",
        Image.__version__,
    )
    print("FFmpeg", ff())
    print("Chinese", font_source()[0])
    cal = {
        "size": [1280, 720],
        "corners": [[506.4, 230.84], [805.35, 232.73], [1129.46, 637.41], [118.38, 615.82]],
    }
    h, p = camera(cal)
    check(
        p is not None
        and np.linalg.norm(np.array(footpoint(h, cal["corners"][0])) - [-5.485, 23.77]) < 0.003,
        "Projection check failed",
    )
    with tempfile.TemporaryDirectory(prefix="tennis-check-") as tmp:
        path = Path(tmp)
        raw = path / "test.mp4"
        with encode(raw, 352, 198, 24, True) as send:
            for i in range(24):
                a = np.full((198, 352, 3), [42, 20, 7], np.uint8)
                text(a, 176, 99, "网球  /  " + str(i + 1), 32, PEARL, "c")
                send(a)
        s = path / "静音测试.wav"
        wavfile(s, np.zeros((RATE, 2), np.float32))
        chap = chapters([("cover", None, 0, 12), ("end", None, 12, 12)], 24, path)
        film = path / "测试 01.mp4"
        mux(raw, film, s, chap)
        verify(film, 1.0, 24, True)
        probe = sp.run(cmd("-i", film, level="info"), stderr=sp.PIPE, check=False).stderr.decode(
            "utf-8", "replace"
        )
        check(
            probe.count("Chapter #") == 2 and "Referenced QT chapter track not found" not in probe,
            "Chapter test failed",
        )
        check(
            image(film, 0.3, 320, 180).max() > 160 and len(audio(film, 0, 0.2)) > 9100,
            "Video/audio readback failed",
        )
    print("OK · local H.264, AAC, Chinese text, chapter markers and court projection")


if __name__ == "__main__":
    main()
