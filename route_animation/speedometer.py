"""Transparent 4K ProRes 4444 speedometer overlay linked to GPS/FIT ride file speed.

```bash
python -m route_animation.speedometer runs "<ride file>"                         # every fast run: clock, km, length, peak
python -m route_animation.speedometer preview "<ride file>" --run 1 --out <dir>  # render one fast run as an alpha overlay
python -m route_animation.speedometer render "<ride file>" --start 200 --end 210 --out <dir>
```

A fast run is any stretch over ``SPEEDO_MPH`` (35 mph) without a break for longer than ``SPEEDO_MIN_S`` (3 s) of ride
time. Speed is read from the device's own speed field when present (otherwise distance over time), smoothed over
``SPEEDO_SMOOTH_S``, and never interpolated across track gaps larger than ``SPEEDO_GAP_S``.
"""

from __future__ import annotations

import argparse
import bisect
import datetime
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from route_animation import style_constants as N
from route_animation.route_style import BODY, FONTS, HEADING, INK, LABEL, ORANGE, PAGE, rgb

MPH_PER_MS = 2.2369362920544
KMH_PER_MPH = 1.609344
FRAME_SIZE = N.EXPORT_SIZE
FPS_TEXT = "30000/1001"
PREFIX = "speedo_"
LOOK_VERSION = 3
PAD = (70, 70, 100, 110)  # left, top, right, bottom
SUPERSAMPLE = 2
GAP_IS_STOP_S = 10.0

Track = list[dict[str, float]]


# ---------------------------------------------------------------------------------------------
# Ride file speed analysis


_RIDES: dict[tuple[str, float, int], tuple[Track, float | None]] = {}


def ride(path: Path | str) -> tuple[Track, float | None]:
    """Read a ride file's track and UTC offset once per process."""
    from route_animation.route_card import read_ride

    path = Path(path)
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime, stat.st_size)
    if key not in _RIDES:
        _RIDES[key] = read_ride(path)
    return _RIDES[key]


class Speed:
    """Smoothed speed in mph by ride second; NaN inside gaps."""

    def __init__(self, track: Track, *, smooth_s: float = N.SPEEDO_SMOOTH_S, gap_s: float = N.SPEEDO_GAP_S) -> None:
        self.t = np.array([float(row["t"]) for row in track])
        km = np.array([float(row["km"]) for row in track])
        device = np.array([float(row["speed"]) if row.get("speed") is not None else np.nan for row in track]) * MPH_PER_MS
        self.gap_s = gap_s
        self.mph = np.full(len(track), np.nan)
        cuts = [0, *(np.nonzero(np.diff(self.t) > gap_s)[0] + 1).tolist(), len(track)]
        self.stretches = [(a, b) for a, b in zip(cuts, cuts[1:]) if b > a]
        for a, b in self.stretches:
            t, raw = self.t[a:b], device[a:b].copy()
            if b - a >= 2:
                with np.errstate(divide="ignore", invalid="ignore"):
                    moved = np.gradient(km[a:b] * 1000.0, t) * MPH_PER_MS
                moved[~np.isfinite(moved)] = np.nan
                raw = np.where(np.isnan(raw), moved, raw)
            self.mph[a:b] = _triangle(t, raw, smooth_s)
        self.stretch_of = np.zeros(len(track), dtype=int)
        for number, (a, b) in enumerate(self.stretches):
            self.stretch_of[a:b] = number

    def at(self, times: Sequence[float] | np.ndarray) -> np.ndarray:
        """Speed in mph at each ride second (linearly interpolated within continuous stretches, NaN in gaps)."""
        x = np.asarray(times, dtype=float)
        out = np.full(x.shape, np.nan)
        if len(self.t) == 0:
            return out
        right = np.searchsorted(self.t, x, side="left")
        exact = (right < len(self.t)) & (self.t[np.minimum(right, len(self.t) - 1)] == x)
        out[exact] = self.mph[right[exact]]
        inner = ~exact & (right > 0) & (right < len(self.t))
        left = right - 1
        inner &= self.stretch_of[np.clip(left, 0, len(self.t) - 1)] == self.stretch_of[np.clip(right, 0, len(self.t) - 1)]
        if inner.any():
            l, r = left[inner], right[inner]
            share = (x[inner] - self.t[l]) / np.maximum(self.t[r] - self.t[l], 1e-9)
            out[inner] = self.mph[l] + (self.mph[r] - self.mph[l]) * share
        return out

    def top(self) -> float:
        return float(np.nanmax(self.mph)) if np.isfinite(self.mph).any() else 0.0


def _triangle(t: np.ndarray, values: np.ndarray, half_s: float) -> np.ndarray:
    """Triangle-weighted moving mean ``half_s`` wide on each side (ignoring NaNs)."""
    if len(t) < 2 or half_s <= 0:
        return values.copy()
    step = float(np.median(np.diff(t))) or 1.0
    reach = min(50, int(math.ceil(half_s / max(step, 1e-3))) + 1)
    total = np.zeros(len(t))
    weight = np.zeros(len(t))
    for shift in range(-reach, reach + 1):
        index = np.arange(len(t)) + shift
        ok = (index >= 0) & (index < len(t))
        other = np.clip(index, 0, len(t) - 1)
        w = np.where(ok, np.maximum(0.0, 1.0 - np.abs(t[other] - t) / half_s), 0.0)
        v = values[other]
        w = np.where(np.isnan(v), 0.0, w)
        total += w * np.nan_to_num(v)
        weight += w
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(weight > 0, total / weight, np.nan)


def fast_runs(track: Track, *, mph: float = N.SPEEDO_MPH, min_s: float = N.SPEEDO_MIN_S, speed: Speed | None = None) -> list[dict[str, Any]]:
    """Every stretch over ``mph`` without a break for longer than ``min_s`` seconds of ride time."""
    speed = speed or Speed(track)
    runs = []
    for a, b in speed.stretches:
        t, v = speed.t[a:b], speed.mph[a:b]
        over = np.nan_to_num(v, nan=-1.0) > mph
        index = 0
        while index < len(v):
            if not over[index]:
                index += 1
                continue
            last = index
            while last + 1 < len(v) and over[last + 1]:
                last += 1
            start = t[index] if index == 0 or np.isnan(v[index - 1]) else t[index - 1] + (mph - v[index - 1]) / (v[index] - v[index - 1]) * (t[index] - t[index - 1])
            end = t[last] if last == len(v) - 1 or np.isnan(v[last + 1]) else t[last] + (v[last] - mph) / (v[last] - v[last + 1]) * (t[last + 1] - t[last])
            if end - start > min_s + 1e-9:
                peak = index + int(np.nanargmax(v[index : last + 1]))
                runs.append({
                    "start": round(float(start), 3),
                    "end": round(float(end), 3),
                    "seconds": round(float(end - start), 2),
                    "peak_mph": round(float(v[peak]), 1),
                    "peak_t": round(float(t[peak]), 2),
                })
            index = last + 1
    for run in runs:
        head = _row_at(track, run["start"])
        run["km"] = round(head["km"], 2)
        run["unix"] = head.get("unix")
    return runs


def gauge_top(top_mph: float) -> float:
    """Next multiple of ``SPEEDO_TICK_MPH`` above ``top_mph`` (42 -> 50, 50 -> 60), never under 50."""
    return float(max(50, (int(top_mph // N.SPEEDO_TICK_MPH) + 1) * N.SPEEDO_TICK_MPH))


def _row_at(track: Track, t: float) -> dict[str, float]:
    times = [row["t"] for row in track]
    index = min(max(1, bisect.bisect_left(times, t)), len(track) - 1)
    left, right = track[index - 1], track[index]
    span = right["t"] - left["t"]
    share = 0.0 if span <= 0 else min(1.0, max(0.0, (t - left["t"]) / span))
    return {key: left[key] + (right[key] - left[key]) * share for key in left if key in right and isinstance(left[key], (int, float))}


def t_at_km(track: Track, km: float) -> float | None:
    """Ride second when the track first reaches ``km``, or None if out of bounds."""
    kms = np.array([row["km"] for row in track])
    if km < kms[0] - 1e-9 or km > kms[-1] + 1e-9:
        return None
    index = int(np.argmax(kms >= km - 1e-9))
    if index == 0:
        return float(track[0]["t"])
    a, b = track[index - 1], track[index]
    share = 0.0 if b["km"] <= a["km"] else (km - a["km"]) / (b["km"] - a["km"])
    return float(a["t"] + (b["t"] - a["t"]) * share)


def km_span(track: Track, km: float) -> tuple[float, float] | None:
    """(arrive_t, leave_t) at ``km``; equal while moving, separated by stop duration when standing."""
    arrive = t_at_km(track, km)
    if arrive is None:
        return None
    kms = np.array([row["km"] for row in track])
    beyond = np.nonzero(kms > km + 1e-9)[0]
    if len(beyond) == 0:
        return arrive, float(track[-1]["t"])
    index = int(beyond[0])
    if index == 0:
        return arrive, arrive
    a, b = track[index - 1], track[index]
    if b["t"] - a["t"] > GAP_IS_STOP_S:
        return arrive, float(b["t"])
    share = 0.0 if b["km"] <= a["km"] else (km - a["km"]) / (b["km"] - a["km"])
    return arrive, max(arrive, float(a["t"] + (b["t"] - a["t"]) * share))


def t_at_clock(track: Track, clock: str, utc_offset_h: float | None = None) -> float | None:
    """Ride second corresponding to a local clock time ('HH:MM:SS' or 'MM-DD HH:MM:SS' / 'YYYY-MM-DD HH:MM:SS')."""
    from route_animation.route_card import LOCAL_UTC_OFFSET_H

    first = track[0].get("unix")
    if first is None:
        return None
    words = str(clock).strip().split()
    if len(words) not in (1, 2):
        raise ValueError(f"{clock!r} is not a clock time (HH:MM:SS, or MM-DD HH:MM:SS on a multi-day ride)")
    parts = [int(part) for part in words[-1].split(":")]
    if len(parts) == 2:
        parts.append(0)
    if len(parts) != 3:
        raise ValueError(f"{clock!r} is not a clock time (HH:MM:SS)")
    zone = datetime.timezone(datetime.timedelta(hours=LOCAL_UTC_OFFSET_H if utc_offset_h is None else utc_offset_h))
    start = datetime.datetime.fromtimestamp(first, zone)
    moment = start.replace(hour=parts[0], minute=parts[1], second=parts[2], microsecond=0)
    if len(words) == 2:
        date = [int(part) for part in words[0].split("-")]
        if len(date) not in (2, 3):
            raise ValueError(f"{clock!r}: date before time must be MM-DD or YYYY-MM-DD")
        moment = moment.replace(month=date[-2], day=date[-1], **({"year": date[0]} if len(date) == 3 else {}))
    elif moment.timestamp() < first - 3600:
        moment += datetime.timedelta(days=1)
    return float(moment.timestamp() - first + track[0]["t"])


def clock_twice(track: Track, clock: str, utc_offset_h: float | None = None) -> bool:
    """True when an undated clock time occurs on two dates inside a multi-day ride."""
    if track[0].get("unix") is None or len(str(clock).split()) != 1:
        return False
    at = t_at_clock(track, clock, utc_offset_h)
    return at is not None and at + 86400.0 <= float(track[-1]["t"])


def clock_of(track: Track, t: float, utc_offset_h: float | None = None) -> str:
    from route_animation.route_card import LOCAL_UTC_OFFSET_H

    first = track[0].get("unix")
    if first is None:
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d} into the ride"
    zone = datetime.timezone(datetime.timedelta(hours=LOCAL_UTC_OFFSET_H if utc_offset_h is None else utc_offset_h))
    return datetime.datetime.fromtimestamp(first + t - track[0]["t"], zone).strftime("%H:%M:%S")


# ---------------------------------------------------------------------------------------------
# Gauge rendering


def _font(name: str, size: float):
    from PIL import ImageFont

    return ImageFont.truetype(str(FONTS / name), int(round(size)))


class Gauge:
    """Transparent outline-only speedometer gauge (supersampled and reduced per frame)."""

    def __init__(self, top_mph: float, size: tuple[int, int] = FRAME_SIZE) -> None:
        from PIL import Image, ImageDraw

        self.top = float(top_mph)
        self.scale = size[0] / 3840.0
        s = self.scale
        width, height = size
        card_w, card_h = (round(value * s) for value in N.SPEEDO_CARD_PX)
        self.card_xy = (width - card_w - round(N.SPEEDO_RIGHT_PX * s), height - card_h - round(N.SPEEDO_BOTTOM_PX * s))
        pad = [round(value * s) for value in PAD]
        self.box = (self.card_xy[0] - pad[0], self.card_xy[1] - pad[1], self.card_xy[0] + card_w + pad[2], self.card_xy[1] + card_h + pad[3])
        self.box = (self.box[0] - (self.box[2] - self.box[0]) % 2, self.box[1] - (self.box[3] - self.box[1]) % 2, self.box[2], self.box[3])
        self.region = (self.box[2] - self.box[0], self.box[3] - self.box[1])
        k = SUPERSAMPLE
        self.k = k
        ox, oy = self.card_xy[0] - self.box[0], self.card_xy[1] - self.box[1]
        self.origin = (ox, oy)
        self.centre = (ox + card_w / 2, oy + N.SPEEDO_ARC_CENTER_PX * s)
        self.radius = N.SPEEDO_ARC_RADIUS_PX * s
        self.width = N.SPEEDO_ARC_WIDTH_PX * s
        self.outline = N.SPEEDO_OUTLINE_PX * s
        o = self.outline
        ink, page = rgb(INK) + (255,), rgb(PAGE) + (255,)
        big = Image.new("RGBA", (self.region[0] * k, self.region[1] * k), (0, 0, 0, 0))
        draw = ImageDraw.Draw(big)
        self._arc(draw, 1.0, rgb(INK), grow=o)
        self._arc(draw, 1.0, rgb(PAGE))
        cx, cy = self.centre
        scale_font = _font(LABEL, N.SPEEDO_SCALE_PX * s * k)
        for value in range(0, int(self.top) + 1, N.SPEEDO_TICK_MPH):
            angle = math.radians(N.SPEEDO_ARC_START_DEG + N.SPEEDO_ARC_SWEEP_DEG * value / self.top)
            r1, r2, r3 = self.radius + 2 * o + 4 * s, self.radius + 2 * o + 26 * s, self.radius + 3 * o + 58 * s
            for inner, outer, color, wide in ((r1 - o, r2 + o, ink, 6 * s + 2 * o), (r1, r2, page, 6 * s)):
                draw.line(
                    ((cx + inner * math.cos(angle)) * k, (cy + inner * math.sin(angle)) * k, (cx + outer * math.cos(angle)) * k, (cy + outer * math.sin(angle)) * k),
                    fill=color,
                    width=round(wide * k),
                )
            draw.text(
                ((cx + r3 * math.cos(angle)) * k, (cy + r3 * math.sin(angle)) * k),
                str(value),
                font=scale_font,
                fill=page,
                anchor="mm",
                stroke_width=round(o * k),
                stroke_fill=ink,
            )
        draw.text(
            (cx * k, (cy + 62 * s) * k),
            "MPH",
            font=_font(LABEL, N.SPEEDO_LABEL_PX * s * k),
            fill=rgb(ORANGE) + (255,),
            anchor="mt",
            stroke_width=round(o * k),
            stroke_fill=ink,
        )
        self.static = _reduce(big, self.region)
        self._figures: dict[int, Any] = {}

    def _arc(self, draw: Any, share: float, color: tuple[int, int, int], grow: float = 0.0) -> None:
        if share <= 0:
            return
        k = self.k
        cx, cy = self.centre[0] * k, self.centre[1] * k
        r = (self.radius + grow) * k
        ends = math.degrees(grow / self.radius)
        draw.arc(
            (cx - r, cy - r, cx + r, cy + r),
            N.SPEEDO_ARC_START_DEG - ends,
            N.SPEEDO_ARC_START_DEG + N.SPEEDO_ARC_SWEEP_DEG * min(1.0, share) + ends,
            fill=color + (255,),
            width=round((self.width + 2 * grow) * k),
        )

    def _figure(self, tenths: int) -> Any:
        from PIL import Image, ImageDraw

        if tenths not in self._figures:
            k, s = self.k, self.scale
            mph = tenths / 10.0
            big = Image.new("RGBA", (self.region[0] * k, self.region[1] * k), (0, 0, 0, 0))
            draw = ImageDraw.Draw(big)
            cx, cy = self.centre
            stroke = {"stroke_width": round(self.outline * k), "stroke_fill": rgb(INK) + (255,)}
            whole, tenth = f"{tenths // 10}", f".{tenths % 10}"
            big_font, small_font = _font(HEADING, N.SPEEDO_FIGURE_PX * s * k), _font(HEADING, N.SPEEDO_TENTH_PX * s * k)
            wide, small = draw.textlength(whole, font=big_font), draw.textlength(tenth, font=small_font)
            left = cx * k - (wide + small) / 2
            draw.text((left, (cy + 40 * s) * k), whole, font=big_font, fill=rgb(PAGE) + (255,), anchor="ls", **stroke)
            draw.text((left + wide, (cy + 40 * s) * k), tenth, font=small_font, fill=rgb(PAGE) + (255,), anchor="ls", **stroke)
            draw.text(
                (cx * k, (cy + 134 * s) * k),
                f"{int(mph * KMH_PER_MPH + 0.5)} km/h",
                font=_font(BODY, N.SPEEDO_SUB_PX * s * k),
                fill=rgb(PAGE) + (255,),
                anchor="mt",
                **stroke,
            )
            self._figures[tenths] = _reduce(big, self.region)
        return self._figures[tenths]

    def frame(self, mph: float, opacity: float = 1.0) -> Any:
        """One RGBA frame of the gauge region at ``mph`` (figure shown to a tenth of a mph)."""
        from PIL import Image, ImageDraw

        shown = int(max(0.0, mph) * 10 + 0.5)
        fill = Image.new("RGBA", (self.region[0] * self.k, self.region[1] * self.k), (0, 0, 0, 0))
        self._arc(ImageDraw.Draw(fill), max(0.0, mph) / self.top, rgb(ORANGE))
        out = Image.alpha_composite(self.static, _reduce(fill, self.region))
        out = Image.alpha_composite(out, self._figure(shown))
        if opacity < 1.0:
            alpha = out.getchannel("A").point(lambda value: int(value * max(0.0, opacity) + 0.5))
            out.putalpha(alpha)
        return out


def _reduce(image: Any, size: tuple[int, int]) -> Any:
    from PIL import Image

    factor = image.size[0] // size[0]
    small = image.convert("RGBa")
    small = small.reduce(factor) if factor > 1 and small.size[0] == size[0] * factor and small.size[1] == size[1] * factor else small.resize(size, Image.LANCZOS)
    return small.convert("RGBA")


def overlay_name(speeds: Sequence[float], top: float) -> str:
    stamp = hashlib.sha1(json.dumps([LOOK_VERSION, round(top, 1), [round(float(value), 2) for value in speeds]]).encode()).hexdigest()[:10]
    return f"{PREFIX}{stamp}.mov"


def render_overlay(
    speeds: Sequence[float],
    target: Path | str,
    top: float,
    *,
    fade_s: float = N.SPEEDO_FADE_S,
    size: tuple[int, int] = FRAME_SIZE,
    fps: float = N.FPS,
) -> Path:
    """Write one frame per value of ``speeds`` (mph) as ProRes 4444 with straight alpha. Never overwrites existing files."""
    target = Path(target)
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    gauge = Gauge(top, size)
    count = len(speeds)
    fade = max(1, int(round(fade_s * fps)))
    part = target.with_name(target.stem + ".part.mov")
    x, y = gauge.box[0], gauge.box[1]
    command = [
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{gauge.region[0]}x{gauge.region[1]}", "-r", FPS_TEXT, "-i", "-",
        "-vf", f"pad={size[0]}:{size[1]}:{x}:{y}:color=black@0.0,scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le,"
               "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
        "-c:v", "prores_aw", "-profile:v", "4", "-vendor", "apl0", "-pix_fmt", "yuva444p10le",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-r", FPS_TEXT, "-an", str(part),
    ]
    encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        for number, mph in enumerate(speeds):
            opacity = min(1.0, (number + 1) / fade, (count - number) / fade)
            encoder.stdin.write(gauge.frame(float(mph) if math.isfinite(float(mph)) else 0.0, opacity).tobytes())
        encoder.stdin.close()
    finally:
        code = encoder.wait()
    if code != 0 or not part.exists():
        part.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg could not write {target}")
    part.replace(target)
    return target


# ---------------------------------------------------------------------------------------------
# CLI


def _parse_time_arg(track: Track, raw: str, offset: float | None) -> float:
    if ":" in raw:
        found = t_at_clock(track, raw, offset)
        if found is None:
            raise ValueError(f"track has no timestamps for clock {raw!r}")
        return found
    return float(raw)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.speedometer", description="Transparent 4K speedometer overlay from a ride file. No network.")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("runs", help="list every fast run in a ride file (clock, km, length, peak)")
    one.add_argument("ride")
    one.add_argument("--mph", type=float, default=N.SPEEDO_MPH, help="minimum speed threshold in mph")
    one.add_argument("--min-s", type=float, default=N.SPEEDO_MIN_S, help="minimum continuous seconds above threshold")
    one.add_argument("--json", action="store_true")

    two = sub.add_parser("preview", help="render one fast run as a transparent ProRes 4444 overlay")
    two.add_argument("ride")
    two.add_argument("--run", type=int, default=0, help="1-based run number from `runs`; 0 picks the fastest")
    two.add_argument("--mph", type=float, default=N.SPEEDO_MPH)
    two.add_argument("--min-s", type=float, default=N.SPEEDO_MIN_S)
    two.add_argument("--out", required=True, help="output folder")

    three = sub.add_parser("render", help="render a custom ride time or clock span as a transparent ProRes 4444 overlay")
    three.add_argument("ride")
    three.add_argument("--start", required=True, help="ride second or local clock time (HH:MM:SS)")
    three.add_argument("--end", required=True, help="ride second or local clock time (HH:MM:SS)")
    three.add_argument("--out", required=True, help="output folder or .mov path")

    args = parser.parse_args(argv)
    track, offset = ride(args.ride)
    speed = Speed(track)
    if args.command == "runs":
        runs = fast_runs(track, mph=args.mph, min_s=args.min_s, speed=speed)
        rows = [
            {
                "run": index + 1,
                "clock": clock_of(track, run["start"], offset),
                "km": run["km"],
                "mile": round(run["km"] / KMH_PER_MPH, 1),
                "seconds": run["seconds"],
                "peak_mph": run["peak_mph"],
                "ride_s": [run["start"], run["end"]],
            }
            for index, run in enumerate(runs)
        ]
        if args.json:
            json.dump({"ride": args.ride, "runs": rows, "top_mph": round(speed.top(), 1), "gauge_top": gauge_top(speed.top())}, sys.stdout, indent=1)
            sys.stdout.write("\n")
            return 0
        print(f"{args.ride}: {len(runs)} fast run(s) over {args.mph:.0f} mph for > {args.min_s:.0f} s; top speed {speed.top():.1f} mph, gauge to {gauge_top(speed.top()):.0f}")
        for row in rows:
            print(f"  {row['run']:3d}  {row['clock']}  km {row['km']:7.2f} (mile {row['mile']:6.1f})  {row['seconds']:5.1f} s  peak {row['peak_mph']:4.1f} mph")
        return 0
    if args.command == "preview":
        runs = fast_runs(track, mph=args.mph, min_s=args.min_s, speed=speed)
        if not runs:
            print("no fast run in this ride file")
            return 1
        run = max(runs, key=lambda one: one["peak_mph"]) if args.run == 0 else runs[args.run - 1]
        count = int(round((run["end"] - run["start"]) * N.FPS))
        values = speed.at([run["start"] + index / N.FPS for index in range(count)])
        values = np.where(np.isfinite(values), values, args.mph)
        top = gauge_top(speed.top())
        target = render_overlay(values, Path(args.out) / overlay_name(values, top), top)
        print(json.dumps({"file": str(target), "run": run, "frames": count, "top": top, "peak_frame": int(np.argmax(values))}, indent=1))
        return 0
    start_s = _parse_time_arg(track, args.start, offset)
    end_s = _parse_time_arg(track, args.end, offset)
    if end_s <= start_s:
        parser.error("--end must be after --start")
    count = int(round((end_s - start_s) * N.FPS))
    values = speed.at([start_s + index / N.FPS for index in range(count)])
    values = np.where(np.isfinite(values), values, 0.0)
    top = gauge_top(speed.top())
    out = Path(args.out)
    target = out if out.suffix.lower() == ".mov" else out / overlay_name(values, top)
    made = render_overlay(values, target, top)
    print(json.dumps({"file": str(made), "start_s": start_s, "end_s": end_s, "frames": count, "top": top}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
