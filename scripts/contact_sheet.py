#!/usr/bin/env python3
"""Build a time-labeled contact sheet around an already identified candidate."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from media import extract_frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--end", type=float, required=True)
    parser.add_argument("--step", type=float, default=0.5)
    parser.add_argument("--width", type=int, default=368)
    args = parser.parse_args()
    if not (0 <= args.start <= args.end and args.step > 0 and args.width >= 160):
        parser.error("Use a nonnegative range, positive step and width of at least 160.")
    args.source = args.source.expanduser()
    if not args.source.is_file():
        parser.error(f"Cannot read source video: {args.source}")
    count = int((args.end - args.start + 1e-8) / args.step) + 1
    if count > 100:
        parser.error("Use a shorter range or larger step to keep the sheet readable.")
    times = [round(args.start + index * args.step, 4) for index in range(count)]

    def sample(time):
        data = extract_frame(args.source, time, width=args.width)
        return Image.open(BytesIO(data)).convert("RGB") if data else None

    with ThreadPoolExecutor(max_workers=4) as pool:
        frames = list(pool.map(sample, times))
    actual = [frame for frame in frames if frame is not None]
    if not actual:
        raise SystemExit("No frames in the requested interval.")
    columns = min(4, count)
    cell_height = max(frame.height for frame in actual) + 23
    sheet = Image.new("RGB", (columns * args.width, ((count + columns - 1) // columns) * cell_height), "#111827")
    draw = ImageDraw.Draw(sheet)
    for index, (time, frame) in enumerate(zip(times, frames)):
        x = index % columns * args.width
        y = index // columns * cell_height
        if frame is not None:
            sheet.paste(frame, (x, y))
        label = f"{time:.2f} s" if frame else f"{time:.2f} s (no frame)"
        draw.text((x + 7, y + cell_height - 18), label, fill="white")
    sheet.save(args.output, quality=90)


if __name__ == "__main__":
    main()
