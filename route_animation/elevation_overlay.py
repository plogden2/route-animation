"""Transparent 4K elevation profile strip overlay filled to the rider's current distance.

Styled like the route cards (``route_style``): sand fill for the whole profile, orange fill up to ``km_now``, ink
profile line over both, and a circular orange-rimmed marker at the current distance with no opaque background panel.

```bash
python -m route_animation.elevation_overlay --track track.json --km 80 --seconds 4 --out overlays/
python -m route_animation.elevation_overlay --track day.fit --km 80 --still elev_preview.png
```
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from route_animation import route_style as RS
from route_animation.style_constants import EXPORT_SIZE, FPS

ELEVATION_MAX_S = 4.0
FADE_S = 0.3
FRAME_SIZE = EXPORT_SIZE
FPS_TEXT = "30000/1001"
KM_PER_MILE = 1.609344
# Full width less title margins, in the bottom quarter of a 4K frame.
BOX = (190, 1660, 3650, 2050)


def _font(name: str, size: int):
    from PIL import ImageFont

    return ImageFont.truetype(str(RS.FONTS / name), size)


def profile(track: Sequence[dict[str, float]], points: int = 1400) -> tuple[np.ndarray, np.ndarray]:
    """Distance (km) and elevation (m) of the ride, resampled evenly and lightly smoothed."""
    km = np.array([float(row["km"]) for row in track if row.get("ele") is not None])
    ele = np.array([float(row["ele"]) for row in track if row.get("ele") is not None])
    order = np.argsort(km, kind="stable")
    km, ele = km[order], ele[order]
    grid = np.linspace(float(km[0]), float(km[-1]), points)
    level = np.interp(grid, km, ele)
    width = max(3, points // 200)
    kernel = np.ones(width) / width
    level = np.convolve(np.pad(level, (width // 2, width - 1 - width // 2), mode="edge"), kernel, mode="valid")
    return grid, level


def strip(track: Sequence[dict[str, float]], km_now: float, *, size: tuple[int, int] = FRAME_SIZE, scale: int = 2) -> Any:
    """Render the elevation strip as an RGBA image of ``BOX``'s size (supersampled ``scale``x then reduced)."""
    from PIL import Image, ImageDraw

    s = size[0] / 3840.0 * scale
    width, height = int((BOX[2] - BOX[0]) * s), int((BOX[3] - BOX[1]) * s)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    grid, level = profile(track)
    total = float(grid[-1])
    label_h = int(70 * s)
    top, base = int(78 * s), height - label_h
    low, high = float(level.min()), float(level.max())
    span = max(1.0, high - low)

    def x_of(km: float) -> float:
        return km / total * (width - 1)

    def y_of(metres: float) -> float:
        return base - (metres - low) / span * (base - top) * 0.92 - (base - top) * 0.04

    xs = [x_of(float(k)) for k in grid]
    ys = [y_of(float(m)) for m in level]
    km_now = min(max(0.0, float(km_now)), total)
    cut = int(np.searchsorted(grid, km_now))
    ink, orange, sand = RS.INK, RS.ORANGE, RS.SAND
    draw.polygon([(xs[0], base), *zip(xs, ys), (xs[-1], base)], fill=sand + "e6")
    ridden = list(zip(xs[:cut], ys[:cut]))
    y_now = float(np.interp(km_now, grid, level))
    if ridden:
        draw.polygon([(xs[0], base), *ridden, (x_of(km_now), y_of(y_now)), (x_of(km_now), base)], fill=orange + "f2")
    draw.line(list(zip(xs, ys)), fill=ink, width=max(2, int(5 * s)), joint="curve")
    draw.line([(0, base), (width, base)], fill=ink, width=max(2, int(4 * s)))
    mx, my = x_of(km_now), y_of(y_now)
    draw.line([(mx, my), (mx, base)], fill=ink, width=max(2, int(7 * s)))
    r = 20 * s
    draw.ellipse([mx - r, my - r, mx + r, my + r], fill="#ffffff", outline=orange, width=max(2, int(9 * s)))
    title = _font(RS.LABEL, int(40 * s))
    mark = _font(RS.LABEL, int(34 * s))
    edge = max(2, int(5 * s))
    draw.text((0, int(6 * s)), "ELEVATION", font=title, fill="#ffffff", stroke_width=edge, stroke_fill=ink)
    miles_total = total / KM_PER_MILE
    step = 25
    for mile in range(0, int(miles_total) + 1, step):
        x = x_of(mile * KM_PER_MILE)
        text = f"{mile} mi"
        w = draw.textlength(text, font=mark)
        x_text = min(max(0, x - w / 2), width - w)
        draw.text((x_text, base + int(14 * s)), text, font=mark, fill="#ffffff", stroke_width=edge, stroke_fill=ink)
    return image.resize((int(width / scale), int(height / scale)), Image.LANCZOS)


def overlay_name(km_now: float, frames: int, track_km: float) -> str:
    key = json.dumps({"km": round(float(km_now), 2), "frames": int(frames), "total": round(float(track_km), 2), "box": BOX, "v": 1})
    return f"elev_{hashlib.sha1(key.encode()).hexdigest()[:10]}.mov"


def render(
    track: Sequence[dict[str, float]],
    km_now: float,
    frames: int,
    target: Path | str,
    *,
    fade_s: float = FADE_S,
    size: tuple[int, int] = FRAME_SIZE,
) -> Path:
    """Write ``frames`` frames of the elevation strip at ``km_now``, faded in and out, as ProRes 4444 with alpha."""
    target = Path(target)
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    picture = np.asarray(strip(track, km_now, size=size), dtype=np.float32)
    height, width = picture.shape[:2]
    scale = size[0] / 3840.0
    pad_x = int(round(BOX[0] * scale))
    pad_y = int(round(BOX[1] * scale))
    fade = max(1, int(round(fade_s * FPS)))
    part = target.with_name(target.stem + ".part.mov")
    command = [
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{width}x{height}", "-r", FPS_TEXT, "-i", "-",
        "-vf", f"pad={size[0]}:{size[1]}:{pad_x}:{pad_y}:color=black@0.0,scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le,"
               "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
        "-c:v", "prores_aw", "-profile:v", "4", "-vendor", "apl0", "-pix_fmt", "yuva444p10le",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-r", FPS_TEXT, "-an", str(part),
    ]
    encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        for number in range(frames):
            opacity = min(1.0, (number + 1) / fade, (frames - number) / fade)
            frame = picture.copy()
            frame[..., 3] *= opacity
            encoder.stdin.write(frame.clip(0, 255).astype(np.uint8).tobytes())
        encoder.stdin.close()
    finally:
        code = encoder.wait()
    if code != 0 or not part.exists():
        part.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg could not write {target}")
    part.replace(target)
    return target


def _load_track_any(path: Path | str) -> list[dict[str, float]]:
    path = Path(path)
    if path.suffix.lower() in (".fit", ".gpx"):
        from route_animation.route_card import load_track

        return load_track(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else raw.get("track") or raw.get("rows")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.elevation_overlay", description="Transparent 4K elevation profile strip overlay. No network.")
    parser.add_argument("--track", required=True, help="track.json, .fit, or .gpx file")
    parser.add_argument("--km", type=float, required=True, help="current distance along the ride in km")
    parser.add_argument("--seconds", type=float, default=ELEVATION_MAX_S, help="overlay duration in seconds")
    parser.add_argument("--still", default=None, help="write a single RGBA PNG preview instead of a movie")
    parser.add_argument("--out", default=None, help="output folder or .mov path")
    args = parser.parse_args(argv)
    track = _load_track_any(args.track)
    if args.still:
        still_path = Path(args.still)
        still_path.parent.mkdir(parents=True, exist_ok=True)
        strip(track, args.km).save(str(still_path))
        print(json.dumps({"still": str(still_path), "km": args.km}, indent=1))
        return 0
    if not args.out:
        parser.error("provide --out (folder or .mov) or --still <png>")
    frames = max(1, int(round(args.seconds * FPS)))
    total_km = float(track[-1]["km"]) if track else 0.0
    out = Path(args.out)
    target = out if out.suffix.lower() == ".mov" else out / overlay_name(args.km, frames, total_km)
    made = render(track, args.km, frames, target)
    print(json.dumps({"file": str(made), "km": args.km, "frames": frames}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
