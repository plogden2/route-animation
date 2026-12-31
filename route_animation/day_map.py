"""The opening map of a later day: one clip, at most six seconds.

The whole route on the whole-route map, the days already ridden in blue, the rest grey, and today's stretch drawn in
as the clip plays. Today's stretch is a few dozen pixels of a 2,700 mile route, so an off-white card on the left
(clear of the route) shows it close up, under the day's plain name, with the town it starts in and, when it is known,
the town it ends in; a ring and a leader tie the card to the stretch on the big map.

```bash
python -m route_animation.day_map --day 2 --out W/pictures/td2_map.mp4 --bed W/src48k.wav
python -m route_animation.day_map --day 2 --out x.mp4 --still 1.0 --png look.png      # one frame, share of the drawing done
```

The position map's card carries the trip's miles ridden before the day ("804.3 MILES", "TRIP TOTAL"): the earlier
days summed from `days_table.json`, `--trip-before` by hand, `--no-trip-total` to leave it off.

In `route_style` (the rules are the "Route animations" table in `style.md`): 3840x2160, 29.97, off-white card, Impact
title, Arial Black labels in ink with a white halo, blue route with a white casing, a bed of riding sound.

What it reads: `assets/route/days.json`, `days_table.json`, `box.json` and `labels.json`, `data/route/basemap.png`
(`route_data build`), and map tiles for the close-up (`data/tiles`; a missing tile is fetched unless `--offline`,
and then the best zoom that is whole on disk is used). The names on it are data: `labels.json` holds the regions,
the route's two ends and each day's towns, and `--start-label` / `--end-label` say them for a day that has none yet.

The file named by `--out` is never written over: if it exists the next free letter is used and the path printed.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from route_animation import route_style as style
from route_animation.route_card import DATA, ROUTE_ASSETS, _ease, basemap, tile_summary
from route_animation.audio_bed import REC709
from route_animation.route_data import day_points, load_days, trip_miles_before
from route_animation.style_constants import DAY_MAP_MAX_S, EXPORT_SIZE, FOOTAGE_RATE

BASE_PICTURE = DATA / "route" / "basemap.png"
LABELS = ROUTE_ASSETS / "labels.json"
# On a 3840 frame, in pixels. The card sits left of the route; its close-up map is this big.
CARD_AT = (170, 250)
CARD_PAD = 54
INSET = (1400, 1160)
ROUTE_GAP = 150       # the least room between the card and the route
DRAW_FROM_S = 0.4     # today's stretch starts drawing here
HOLD_S = 1.3          # and is whole this long before the clip ends
PUSH = 0.03           # a slow push in over the clip, so the finished map is never a frozen frame
START_GREEN = (0x50, 0x9A, 0x2E)  # BGR: the route's first point, as on the Day One opening map
FINISH_RED = (0x2E, 0x2E, 0xD0)


# --------------------------------------------------------------------------
# Text and cards (ported from the Day One opening map)

_patches: dict[Any, tuple[np.ndarray, np.ndarray]] = {}


def text_patch(text: str, size: int, font: str | None = None, fill: str | None = None, halo: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Text as premultiplied BGR and alpha. Ink Arial Black with a white halo for text on a map; `halo=False` on a card."""
    from PIL import Image, ImageDraw, ImageFont

    key = (text, size, font, fill, halo)
    if key not in _patches:
        face = ImageFont.truetype(str(style.FONTS / (font or style.LABEL)), max(4, size))
        stroke = max(1, round(size * 0.09)) if halo else 0
        ink = style.rgb(fill or style.INK)
        box = face.getbbox(text, stroke_width=stroke)
        image = Image.new("RGBA", (box[2] - box[0] + 8, box[3] - box[1] + 8), (0, 0, 0, 0))
        ImageDraw.Draw(image).text((4 - box[0], 4 - box[1]), text, font=face, fill=ink + (255,), stroke_width=stroke, stroke_fill=(255, 255, 255, 255))
        raw = np.asarray(image).astype(np.float32) / 255.0
        _patches[key] = (raw[:, :, 2::-1] * raw[:, :, 3:4], raw[:, :, 3:4])
    return _patches[key]


def put(frame: np.ndarray, patch: tuple[np.ndarray, np.ndarray], x: float, y: float, alpha: float = 1.0) -> None:
    """Lay a patch on a frame with its top left at (x, y)."""
    if alpha <= 0:
        return
    color, cover = patch
    h, w = cover.shape[:2]
    height, width = frame.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(width, x + w), min(height, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    c = color[y0 - y : y1 - y, x0 - x : x1 - x] * alpha
    a = cover[y0 - y : y1 - y, x0 - x : x1 - x] * alpha
    region = frame[y0:y1, x0:x1].astype(np.float32) / 255.0
    frame[y0:y1, x0:x1] = np.clip((region * (1 - a) + c) * 255.0, 0, 255).astype(np.uint8)


def plate(frame: np.ndarray, x: int, y: int, w: int, h: int, k: float) -> None:
    """An off-white rounded card with a soft shadow, as on the bike pages."""
    from PIL import Image, ImageDraw, ImageFilter

    radius, spread = max(2, round(34 * k)), max(2, round(30 * k))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    cover = (np.asarray(mask).astype(np.float32) / 255.0)[:, :, None]
    shade = Image.new("L", (w + 2 * spread, h + 2 * spread), 0)
    ImageDraw.Draw(shade).rounded_rectangle((spread, spread, w + spread - 1, h + spread - 1), radius=radius, fill=255)
    shadow = np.asarray(shade.filter(ImageFilter.GaussianBlur(max(1.0, 14 * k)))).astype(np.float32)[:, :, None] / 255.0 * 0.30
    put(frame, (np.zeros_like(shadow.repeat(3, axis=2)), shadow), x - spread + 6 * k, y - spread + 12 * k)
    put(frame, (np.array(style.bgr(style.PAGE), dtype=np.float32)[None, None, :] / 255.0 * cover, cover), x, y)


def _line(frame: np.ndarray, points: np.ndarray, color: tuple[int, int, int], width: float, casing: float = 0.0) -> None:
    """A round-jointed line through pixel points, over a white casing when one is asked for."""
    import cv2

    if len(points) < 2:
        return
    shaped = (points * 16).astype(np.int32).reshape(-1, 1, 2)
    if casing:
        cv2.polylines(frame, [shaped], False, (255, 255, 255), max(1, round(casing)), cv2.LINE_AA, shift=4)
    cv2.polylines(frame, [shaped], False, color, max(1, round(width)), cv2.LINE_AA, shift=4)


def _dot(frame: np.ndarray, at: Sequence[float], radius: float, color: tuple[int, int, int], ring: tuple[int, int, int] | None = None) -> None:
    """A filled circle; with ``ring`` a white dot inside a ring of that colour (the rider's own dot)."""
    import cv2

    centre = (int(round(at[0])), int(round(at[1])))
    if ring is not None:
        cv2.circle(frame, centre, max(2, round(radius)), ring, -1, cv2.LINE_AA)
        cv2.circle(frame, centre, max(1, round(radius * 0.62)), (255, 255, 255), -1, cv2.LINE_AA)
    else:
        cv2.circle(frame, centre, max(2, round(radius * 1.36)), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(frame, centre, max(1, round(radius)), color, -1, cv2.LINE_AA)


# --------------------------------------------------------------------------
# Names


def day_labels(labels: dict[str, Any], day: int, *, start: str | None = None, end: str | None = None) -> tuple[str, str]:
    """The town a day starts in and the town it ends in ("" when not known).

    A day starts where the day before ended, so a day with no start of its own takes that. Names given on the
    command line win over the file.
    """
    rows = labels.get("days", {})
    here, before = rows.get(str(day), {}), rows.get(str(day - 1), {})
    first = start or here.get("start") or before.get("end") or (labels.get("route", {}).get("start", "") if day == 1 else "")
    return first, end or here.get("end", "")


def inset_window(points: Sequence[Sequence[float]], aspect: float, pad: float = 1.3) -> tuple[float, float, float, float]:
    """West, east, south, north of the close-up: today's stretch with room round it, the shape of the card's map."""
    lon = np.array([p[0] for p in points])
    lat = np.array([p[1] for p in points])
    squeeze = math.cos(math.radians(float(lat.mean())))
    half_h = max((lat.max() - lat.min()) / 2 * pad, (lon.max() - lon.min()) / 2 * squeeze * pad / aspect, 0.05)
    half_w = half_h * aspect / squeeze
    c_lon, c_lat = (lon.max() + lon.min()) / 2, (lat.max() + lat.min()) / 2
    return c_lon - half_w, c_lon + half_w, c_lat - half_h, c_lat + half_h


def card_box(route_x_min: float, width: int) -> tuple[int, int, int, int]:
    """x, y, w, h of the card on a frame ``width`` wide, kept `ROUTE_GAP` clear of the route's leftmost pixel."""
    k = width / 3840.0
    x, y = round(CARD_AT[0] * k), round(CARD_AT[1] * k)
    w = round((INSET[0] + 2 * CARD_PAD) * k)
    if x + w > route_x_min - ROUTE_GAP * k:
        raise RuntimeError("the route runs under the day card: this map's frame leaves no room on the left")
    return x, y, w, 0


# --------------------------------------------------------------------------


def render_day_map(
    day: int,
    target: Path | str,
    *,
    title: str | None = None,
    assets: Path | str = ROUTE_ASSETS,
    base_picture: Path | str = BASE_PICTURE,
    labels: dict[str, Any] | None = None,
    start_label: str | None = None,
    end_label: str | None = None,
    seconds: float = DAY_MAP_MAX_S,
    size: tuple[int, int] = EXPORT_SIZE,
    tiles: Path | str | None = None,
    network: bool = True,
    plain: bool = False,
    bed_source: Path | str | None = None,
    still: float | None = None,
    still_path: Path | str | None = None,
    force: bool = False,
    report: dict[str, Any] | None = None,
) -> Path:
    """Render the day's opening map, or one still of it, and return the file written.

    ``plain`` allows a close-up with no tile map behind it (an enlarged piece of the whole-route picture, or a flat
    page when that is missing too): for a look and for tests, not for a timeline. ``report`` is filled with what was
    drawn. A clip longer than `DAY_MAP_MAX_S` is refused.
    """
    import cv2

    if seconds > DAY_MAP_MAX_S + 1e-6:
        raise ValueError(f"a day's map is at most {DAY_MAP_MAX_S:g} s")
    report = report if report is not None else {}
    assets, target = Path(assets), Path(target)
    width, height = size
    k = width / 3840.0
    title = title or style.day_title(day)
    days, table = load_days(assets)
    parts = day_points(days, table, day)
    if labels is None:
        labels = json.loads(LABELS.read_text(encoding="utf-8")) if LABELS.exists() else {}
    first_name, last_name = day_labels(labels, day, start=start_label, end=end_label)
    box = json.loads((assets / "box.json").read_text(encoding="utf-8"))
    blue, grey, ink = style.bgr(style.BLUE), style.bgr(style.AHEAD), style.bgr(style.INK)

    def to_xy(points: Sequence[Sequence[float]]) -> np.ndarray:
        rows = np.array(points, dtype=float).reshape(-1, 2)
        return np.stack([(rows[:, 0] - box["west"]) / (box["east"] - box["west"]) * width, (box["north"] - rows[:, 1]) / (box["north"] - box["south"]) * height], axis=1)

    # ---- the whole route, on the whole-route picture
    if Path(base_picture).exists():
        base = cv2.resize(cv2.imread(str(base_picture)), (width, height), interpolation=cv2.INTER_AREA)
    elif plain:
        base = np.full((height, width, 3), style.bgr("#cfc8b8"), dtype=np.uint8)
    else:
        raise RuntimeError(f"{base_picture} is missing: the whole-route map. Make it with `python -m route_animation.route_data build`, or pass --plain.")
    clean = base.copy()
    whole = [point for key in sorted(days, key=int) for point in days[key]]
    route_xy, ridden_xy, today_xy = to_xy(whole), to_xy(parts["ridden"]), to_xy(parts["today"])
    _line(base, route_xy, grey, 14 * k, casing=26 * k)
    _line(base, ridden_xy, blue, 14 * k)
    ends = labels.get("route", {})
    _dot(base, route_xy[0], 25 * k, START_GREEN)
    if ends.get("start"):
        put(base, text_patch(ends["start"], round(64 * k)), route_xy[0][0] + 54 * k, route_xy[0][1] - 50 * k)
    finish = (int(route_xy[-1][0]), int(route_xy[-1][1]))
    cv2.rectangle(base, (finish[0] - round(32 * k), finish[1] - round(32 * k)), (finish[0] + round(32 * k), finish[1] + round(32 * k)), (255, 255, 255), -1, cv2.LINE_AA)
    cv2.rectangle(base, (finish[0] - round(23 * k), finish[1] - round(23 * k)), (finish[0] + round(23 * k), finish[1] + round(23 * k)), FINISH_RED, -1, cv2.LINE_AA)
    if ends.get("finish"):
        patch = text_patch(ends["finish"], round(64 * k))
        put(base, patch, finish[0] - 60 * k - patch[1].shape[1], finish[1] - 44 * k)  # left of the marker: never off the frame

    # ---- the card: the day's name over a close map of today's stretch
    card_x, card_y, card_w, _ = card_box(float(route_xy[:, 0].min()), width)
    pad = round(CARD_PAD * k)
    head = text_patch(title, round(150 * k), style.HEADING, style.INK, halo=False)
    rule_y = card_y + pad + head[1].shape[0] + round(26 * k)
    map_x, map_y = card_x + pad, rule_y + round(4 * k) + round(30 * k)
    map_w, map_h = round(INSET[0] * k), round(INSET[1] * k)
    card_h = map_y + map_h + pad - card_y
    hidden = []
    for region in labels.get("regions", []):
        patch = text_patch(region["name"], round(46 * k))
        at = to_xy([[region["lon"], region["lat"]]])[0]
        left, top = at[0] - patch[1].shape[1] / 2, at[1]
        if left < card_x + card_w + 20 * k and left + patch[1].shape[1] > card_x - 20 * k and top < card_y + card_h + 20 * k and top + patch[1].shape[0] > card_y - 20 * k:
            hidden.append(region["name"])  # the card would cover it: half a name is worse than none
            continue
        put(base, patch, left, top, 0.92)
    plate(base, card_x, card_y, card_w, card_h, k)
    put(base, head, card_x + pad, card_y + pad)
    base[rule_y : rule_y + max(1, round(4 * k)), card_x + pad : card_x + card_w - pad] = ink
    west, east, south, north = inset_window(parts["today"], map_w / map_h)
    map_report: dict[str, Any] = {}
    close = basemap(west, east, south, north, map_w, tiles, network=network, report=map_report)
    if close is None:
        if not plain:
            raise RuntimeError(
                f"no map picture for the day's close-up: {len(map_report.get('missing', []))} tiles of zoom {map_report.get('zoom_wanted')} are not in "
                f"{map_report.get('tiles')}. Run once with the network, or pass --plain."
            )
        # An enlarged piece of the whole-route picture: soft, but the right place.
        (x0, y0), (x1, y1) = to_xy([[west, north]])[0], to_xy([[east, south]])[0]
        x0, y0, x1, y1 = (int(max(0, min(limit - 2, value))) for value, limit in ((x0, width), (y0, height), (x1, width), (y1, height)))
        piece = cv2.resize(clean[y0 : max(y0 + 2, y1), x0 : max(x0 + 2, x1)], (map_w, map_h), interpolation=cv2.INTER_CUBIC)
    else:
        piece = cv2.cvtColor(cv2.resize(np.ascontiguousarray(close[:, :, :3]), (map_w, map_h), interpolation=cv2.INTER_LANCZOS4), cv2.COLOR_RGB2BGR)

    def to_close(points: Sequence[Sequence[float]]) -> np.ndarray:
        rows = np.array(points, dtype=float).reshape(-1, 2)
        return np.stack([(rows[:, 0] - west) / (east - west) * map_w, (north - rows[:, 1]) / (north - south) * map_h], axis=1)

    close_today = to_close(parts["today"])
    borders = assets / "borders.json"
    if borders.exists():  # the state border: one solid grey line, as on the end card
        for line in json.loads(borders.read_text(encoding="utf-8"))["lines"]:
            _line(piece, to_close([[lon, lat] for lat, lon in line]), style.bgr(style.GREY), 5 * k)
    for stretch, color in ((parts["ridden"], blue), (parts["ahead"], grey)):
        if len(stretch) >= 2:
            _line(piece, to_close(stretch), color, 10 * k, casing=20 * k)
    _line(piece, close_today, grey, 10 * k, casing=20 * k)
    base[map_y : map_y + map_h, map_x : map_x + map_w] = piece
    cv2.rectangle(base, (map_x, map_y), (map_x + map_w - 1, map_y + map_h - 1), ink, max(1, round(3 * k)))
    close_today = close_today + np.array([map_x, map_y])

    # ---- the ring and the leader that tie the card to the stretch on the big map
    centre = (today_xy.min(axis=0) + today_xy.max(axis=0)) / 2
    radius = max(80 * k, float(np.hypot(*(today_xy.max(axis=0) - today_xy.min(axis=0))) / 2 * 1.35))
    anchor = np.array([card_x + card_w, map_y + map_h * 0.5])
    toward = (centre - anchor) / max(1e-6, float(np.hypot(*(centre - anchor))))
    leader = np.array([anchor, centre - toward * radius])
    for color, thick in (((255, 255, 255), 12 * k), (ink, 5 * k)):
        cv2.line(base, tuple(int(v) for v in leader[0]), tuple(int(v) for v in leader[1]), color, max(1, round(thick)), cv2.LINE_AA)
        cv2.circle(base, (int(centre[0]), int(centre[1])), int(radius), color, max(1, round(thick)), cv2.LINE_AA)

    def along(points: np.ndarray) -> np.ndarray:
        steps = np.hypot(*np.diff(points, axis=0).T) if len(points) > 1 else np.zeros(0)
        return np.concatenate([[0.0], np.cumsum(steps) / max(1e-9, steps.sum())])

    share_big, share_close = along(today_xy), along(close_today)
    inset_right = map_x + map_w

    def name_spot(text: str, at: np.ndarray, size: int) -> tuple[float, float] | None:
        """Where a town's name goes beside its marker on the close-up: right of it, else left; None when neither fits."""
        patch = text_patch(text, size)
        wide, tall = patch[1].shape[1], patch[1].shape[0]
        y = min(max(map_y + 8 * k, at[1] - tall / 2), map_y + map_h - tall - 8 * k)
        for x in (at[0] + 40 * k, at[0] - 40 * k - wide):
            if x >= map_x + 8 * k and x + wide <= inset_right - 8 * k:
                return x, y
        return None

    names = [(text, at) for text, at in ((first_name, close_today[0]), (last_name, close_today[-1])) if text]
    # The largest size at which every name fits beside its marker; the smallest when none does.
    name_size = next((size for size in (round(54 * k), round(46 * k), round(38 * k)) if all(name_spot(text, at, size) for text, at in names)), round(38 * k))

    def name_at(frame: np.ndarray, text: str, at: np.ndarray, alpha: float) -> None:
        if not text or alpha <= 0:
            return
        patch = text_patch(text, name_size)
        spot = name_spot(text, at, name_size)
        if spot is None:  # a long name by a marker in the middle: under the marker, kept inside the map
            spot = (min(max(map_x + 8 * k, at[0] - patch[1].shape[1] / 2), inset_right - 8 * k - patch[1].shape[1]), min(at[1] + 34 * k, map_y + map_h - patch[1].shape[0] - 8 * k))
        put(frame, patch, spot[0], spot[1], alpha)

    frame_count = max(2, int(math.floor(seconds * float(FOOTAGE_RATE) + 1e-6)))  # whole frames, never over the limit
    length = frame_count / float(FOOTAGE_RATE)

    def draw(t: float) -> np.ndarray:
        progress = _ease((t - DRAW_FROM_S) / max(0.1, length - DRAW_FROM_S - HOLD_S))
        frame = base.copy()
        for points, shares, line_w, casing_w, dot_r in ((today_xy, share_big, 14 * k, 26 * k, 30 * k), (close_today, share_close, 18 * k, 30 * k, 26 * k)):
            count = int(np.searchsorted(shares, progress, side="right"))
            _line(frame, points[: max(0, count)], blue, line_w, casing=casing_w)
            _dot(frame, points[min(len(points) - 1, max(0, count - 1))], dot_r, blue, ring=blue)
        _dot(frame, close_today[0], 15 * k, blue)
        name_at(frame, first_name, close_today[0], 1.0)
        arrived = min(1.0, max(0.0, (progress - 0.9) / 0.1))
        if arrived > 0:
            _dot(frame, close_today[-1], 15 * k, blue, ring=blue)
            name_at(frame, last_name, close_today[-1], arrived)
        zoom = 1.0 + PUSH * min(1.0, t / max(1e-6, length))
        return cv2.warpAffine(frame, cv2.getRotationMatrix2D((width / 2, height / 2), 0.0, zoom), (width, height), flags=cv2.INTER_LINEAR)

    def fill_report(path: Path) -> None:
        report.update({"path": str(path), "day": day, "title": title, "start": first_name, "end": last_name, "seconds": round(length, 3),
                       "frames": frame_count, "label_end": math.floor(frame_count / float(FOOTAGE_RATE) * 1000) / 1000,
                       "ridden_points": len(parts["ridden"]), "today_points": len(parts["today"]),
                       "close_up": "plain" if close is None else tile_summary(map_report),
                       "card": [card_x, card_y, card_w, card_h], "labels_left_off": hidden, "route_left_px": round(float(route_xy[:, 0].min()))})

    if still is not None:
        picture = Path(still_path or target.with_suffix(".png"))
        picture.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(picture), draw(still * length))
        fill_report(picture)
        return picture

    from route_animation.audio_bed import decode, lufs
    from route_animation.audio_bed import bed

    target = target if force else style.next_free(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    rate = f"{FOOTAGE_RATE.numerator}/{FOOTAGE_RATE.denominator}"
    with tempfile.TemporaryDirectory() as folder:
        wave = bed(length, Path(folder) / "bed.wav", source=bed_source, fade_in_s=0.08, fade_out_s=0.08)
        report["sound"] = {"from": str(bed_source) if bed_source else "the committed riding loop", "lufs": lufs(decode(wave)[: int(length * 48000)])}
        command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", rate, "-i", "-", "-i", str(wave),
                   "-map", "0:v:0", "-map", "1:a:0", "-shortest", "-vf", f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{REC709}", "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
                   "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                   "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-r", rate, str(target)]
        encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
        for number in range(frame_count):
            encoder.stdin.write(draw(number / float(FOOTAGE_RATE)).tobytes())
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise RuntimeError(f"ffmpeg could not write {target}")
    fill_report(target)
    return target


# --------------------------------------------------------------------------
# The position map: where he is on the whole route, at what time, then a zoom in on the spot


# Seconds of the clip: the whole route held with his dot pulsing, then the zoom, then the close map held.
POS_HOLD_S = 1.0
POS_ZOOM_END_S = 4.6
# The close view at the end of the zoom, in degrees of latitude top to bottom (about 50 km).
POS_FINAL_LAT = 0.45
# Two tile layers carry the zoom where the whole-route picture goes soft: a middle one and a close one, each a window
# round his dot this many times the view it first takes over from, at this many pixels across.
POS_MID_LAT, POS_MID_PX = 2.6, 6144
POS_CLOSE_LAT, POS_CLOSE_PX = 0.8, 5120


TRIP_LABEL = "TRIP TOTAL"
TRIP_PX = 120   # the trip's miles on the card, on a 3840 frame: under the clock's 210, over the date's 52


def trip_total_words(miles: float) -> str:
    """The trip's miles as a card prints them: one decimal, a comma at the thousand ("1,152.4 MILES")."""
    return f"{float(miles):,.1f} MILES"


def clock_words(clock: str) -> tuple[str, str]:
    """``"2026-06-13 05:11 MDT"`` (``route_data figures``' start clock) as ``("5:11 AM", "SATURDAY, JUNE 13")``."""
    import datetime as dt

    stamp = dt.datetime.strptime(" ".join(clock.split()[:2]), "%Y-%m-%d %H:%M")
    hour = stamp.strftime("%I").lstrip("0") or "12"
    return f"{hour}:{stamp.strftime('%M %p')}", f"{stamp.strftime('%A').upper()}, {stamp.strftime('%B').upper()} {stamp.day}"


def zoom_window(t: float, length: float, box: dict[str, float], at: Sequence[float], aspect: float) -> tuple[float, float, float, float]:
    """West, east, south, north of the view at ``t``: the whole box until `POS_HOLD_S`, a zoom that is even on a log
    scale and moves the centre onto ``at`` as it narrows, then the close view held. The lon span keeps the frame's
    shape at the view's own latitude, so the close map is not stretched; at the whole box it is the box itself."""
    whole_lat = box["north"] - box["south"]
    share = _ease((t - POS_HOLD_S) / max(1e-6, min(POS_ZOOM_END_S, length) - POS_HOLD_S))
    lat_span = math.exp(math.log(whole_lat) + (math.log(POS_FINAL_LAT) - math.log(whole_lat)) * share)
    pull = (whole_lat - lat_span) / max(1e-9, whole_lat - POS_FINAL_LAT)   # 0 at the whole box, 1 at the close view
    c_lon = (box["west"] + box["east"]) / 2 + (at[0] - (box["west"] + box["east"]) / 2) * pull
    c_lat = (box["south"] + box["north"]) / 2 + (at[1] - (box["south"] + box["north"]) / 2) * pull
    box_squeeze = (box["east"] - box["west"]) / whole_lat           # lon per lat of the whole picture
    near_squeeze = aspect / math.cos(math.radians(c_lat))          # lon per lat of a true-shaped view at c_lat
    lon_span = lat_span * (box_squeeze + (near_squeeze - box_squeeze) * pull)
    return c_lon - lon_span / 2, c_lon + lon_span / 2, c_lat - lat_span / 2, c_lat + lat_span / 2


def render_position_map(
    day: int,
    target: Path | str,
    *,
    clock: str,
    place: str | None = None,
    trip_before_mi: float | None = None,
    title: str | None = None,
    assets: Path | str = ROUTE_ASSETS,
    base_picture: Path | str = BASE_PICTURE,
    labels: dict[str, Any] | None = None,
    seconds: float = DAY_MAP_MAX_S,
    size: tuple[int, int] = EXPORT_SIZE,
    tiles: Path | str | None = None,
    network: bool = True,
    plain: bool = False,
    bed_source: Path | str | None = None,
    still: float | None = None,
    still_path: Path | str | None = None,
    force: bool = False,
    report: dict[str, Any] | None = None,
) -> Path:
    """The opening map of a later day as the rider asked for it: the whole route with the days ridden in blue and his
    dot where today starts, the clock and the date the ride file starts at, then a zoom in on the spot.

    Patrick, on TD-2 v1.4 (2026-11-24): "Replace it with a map of the full route, marker on my current position,
    current time (start time of ride file) and zoom in on the current position." The card (the day, the clock, the
    date, the town) stays top left over the whole clip. ``clock`` is ``route_data figures``' start clock.

    ``trip_before_mi`` is the trip's miles ridden before today (``route_data.trip_miles_before``): the card shows it
    under a second rule as "804.3 MILES" over "TRIP TOTAL" (his note of 2026-12-09: the trip's total mileage on the
    start and the end animation). None leaves it off, as the cards of Days 2 to 6 were made.
    """
    import cv2

    if seconds > DAY_MAP_MAX_S + 1e-6:
        raise ValueError(f"a day's map is at most {DAY_MAP_MAX_S:g} s")
    report = report if report is not None else {}
    assets, target = Path(assets), Path(target)
    width, height = size
    k = width / 3840.0
    aspect = width / height
    title = title or style.day_title(day)
    days, table = load_days(assets)
    parts = day_points(days, table, day)
    if labels is None:
        labels = json.loads(LABELS.read_text(encoding="utf-8")) if LABELS.exists() else {}
    first_name, _last = day_labels(labels, day)
    place = place if place is not None else first_name
    time_words, date_words = clock_words(clock)
    box = json.loads((assets / "box.json").read_text(encoding="utf-8"))
    blue, grey, ink = style.bgr(style.BLUE), style.bgr(style.AHEAD), style.bgr(style.INK)
    at = parts["today"][0]

    if Path(base_picture).exists():
        whole_picture = cv2.imread(str(base_picture))
    elif plain:
        whole_picture = np.full((height, width, 3), style.bgr("#cfc8b8"), dtype=np.uint8)
    else:
        raise RuntimeError(f"{base_picture} is missing: the whole-route map. Make it with `python -m route_animation.route_data build`, or pass --plain.")
    pic_h, pic_w = whole_picture.shape[:2]

    # The tile layers, each a box round his dot in true shape at its latitude.
    layers: list[dict[str, Any]] = []
    for name, lat_span, pixels in (("mid", POS_MID_LAT, POS_MID_PX), ("close", POS_CLOSE_LAT, POS_CLOSE_PX)):
        lon_span = lat_span * aspect / math.cos(math.radians(at[1]))
        west, east, south, north = at[0] - lon_span / 2, at[0] + lon_span / 2, at[1] - lat_span / 2, at[1] + lat_span / 2
        layer_report: dict[str, Any] = {}
        picture = basemap(west, east, south, north, round(pixels * k), tiles, network=network, report=layer_report)
        if picture is None:
            if not plain:
                raise RuntimeError(f"no {name} map for the zoom: {len(layer_report.get('missing', []))} tiles of zoom {layer_report.get('zoom_wanted')} "
                                   f"are not in {layer_report.get('tiles')}. Run once with the network, or pass --plain.")
            continue
        picture = cv2.cvtColor(np.ascontiguousarray(picture[:, :, :3]), cv2.COLOR_RGB2BGR)
        layers.append({"name": name, "lat": lat_span, "box": (west, east, south, north), "picture": picture, "report": tile_summary(layer_report)})

    def crop(picture: np.ndarray, pic_box: Sequence[float], view: Sequence[float]) -> np.ndarray:
        """The view cut out of a picture that spans ``pic_box`` (lon and lat linear across it), at the frame's size."""
        p_west, p_east, p_south, p_north = pic_box
        v_west, v_east, v_south, v_north = view
        h, w = picture.shape[:2]
        sx, sy = w / (p_east - p_west), h / (p_north - p_south)
        matrix = np.array([[(v_east - v_west) * sx / width, 0, (v_west - p_west) * sx], [0, (v_north - v_south) * sy / height, (p_north - v_north) * sy]], dtype=np.float64)
        return cv2.warpAffine(picture, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)

    whole_box = (box["west"], box["east"], box["south"], box["north"])
    whole = [point for key in sorted(days, key=int) for point in days[key]]

    # ---- the card: the day, the clock, the date, the town
    pad = round(CARD_PAD * k)
    head = text_patch(title, round(150 * k), style.HEADING, style.INK, halo=False)
    big = text_patch(time_words, round(210 * k), style.HEADING, style.INK, halo=False)
    when = text_patch(date_words, round(52 * k), style.LABEL, style.ORANGE, halo=False)
    where = text_patch(place, round(46 * k), style.BODY, style.GREY, halo=False) if place else None
    trip_words = trip_total_words(trip_before_mi) if trip_before_mi is not None else None
    trip = text_patch(trip_words, round(TRIP_PX * k), style.HEADING, style.INK, halo=False) if trip_words else None
    trip_label = text_patch(TRIP_LABEL, round(52 * k), style.LABEL, style.ORANGE, halo=False) if trip_words else None
    card_x, card_y = round(CARD_AT[0] * k), round(CARD_AT[1] * k)
    card_w = max(patch[1].shape[1] for patch in (head, big, when, *([where] if where else []), *([trip, trip_label] if trip else []))) + 2 * pad
    rule_y = card_y + pad + head[1].shape[0] + round(22 * k)
    big_y = rule_y + round(34 * k)
    when_y = big_y + big[1].shape[0] + round(18 * k)
    where_y = when_y + when[1].shape[0] + round(16 * k)
    text_end = where_y + where[1].shape[0] if where else when_y + when[1].shape[0]
    trip_rule_y = text_end + round(30 * k)
    trip_y = trip_rule_y + round(30 * k)
    trip_label_y = trip_y + (trip[1].shape[0] if trip else 0) + round(16 * k)
    card_h = (trip_label_y + trip_label[1].shape[0] if trip else text_end) + pad - card_y
    card = np.zeros((height, width, 3), dtype=np.uint8)
    plate(card, card_x, card_y, card_w, card_h, k)
    put(card, head, card_x + pad, card_y + pad)
    card[rule_y : rule_y + max(1, round(4 * k)), card_x + pad : card_x + card_w - pad] = ink
    put(card, big, card_x + pad, big_y)
    put(card, when, card_x + pad, when_y)
    if where:
        put(card, where, card_x + pad, where_y)
    if trip:
        card[trip_rule_y : trip_rule_y + max(1, round(4 * k)), card_x + pad : card_x + card_w - pad] = ink
        put(card, trip, card_x + pad, trip_y)
        put(card, trip_label, card_x + pad, trip_label_y)
    report["trip"] = {"before_mi": trip_before_mi, "card_reads": [trip_words, TRIP_LABEL]} if trip_words else None
    card_cover = np.zeros((height, width), dtype=np.uint8)
    plate_mask = np.zeros((height, width, 3), dtype=np.uint8)
    plate(plate_mask, card_x, card_y, card_w, card_h, k)
    card_cover[(card.astype(int).sum(axis=2) > 0) | (plate_mask.astype(int).sum(axis=2) > 0)] = 255

    town = text_patch(place.split(",")[0] if place else "", round(70 * k)) if place else None
    frame_count = max(2, int(math.floor(seconds * float(FOOTAGE_RATE) + 1e-6)))
    length = frame_count / float(FOOTAGE_RATE)

    def draw(t: float) -> np.ndarray:
        view = zoom_window(t, length, box, at, aspect)
        frame = crop(whole_picture, whole_box, view)
        lat_span = view[3] - view[2]
        for layer in layers:
            # A layer takes over from the one under it as the view narrows from 1.6 to 1.0 times its first view.
            first_view = layer["lat"] / (1.6 if layer["name"] == "mid" else 1.3)
            weight = min(1.0, max(0.0, (math.log(first_view * 1.6) - math.log(lat_span)) / math.log(1.6)))
            if weight > 0:
                frame = cv2.addWeighted(crop(layer["picture"], layer["box"], view), weight, frame, 1.0 - weight, 0)

        def to_view(points: Sequence[Sequence[float]]) -> np.ndarray:
            rows = np.array(points, dtype=float).reshape(-1, 2)
            return np.stack([(rows[:, 0] - view[0]) / (view[1] - view[0]) * width, (view[3] - rows[:, 1]) / (view[3] - view[2]) * height], axis=1)

        _line(frame, to_view(whole), grey, 14 * k, casing=26 * k)
        _line(frame, to_view(parts["ridden"] + parts["today"][:1]), blue, 14 * k)
        dot = to_view([at])[0]
        pulse = (t % 1.2) / 1.2
        ring = 34 * k + 70 * k * pulse
        cv2.circle(frame, (int(dot[0]), int(dot[1])), int(ring), (255, 255, 255), max(1, round(6 * k)), cv2.LINE_AA)
        cv2.circle(frame, (int(dot[0]), int(dot[1])), int(ring), blue, max(1, round(3 * k)), cv2.LINE_AA) if pulse < 0.85 else None
        _dot(frame, dot, 34 * k, blue, ring=blue)
        closeness = min(1.0, max(0.0, (math.log(1.5) - math.log(lat_span)) / (math.log(1.5) - math.log(POS_FINAL_LAT))))
        if town is not None and closeness > 0.6:
            put(frame, town, dot[0] + 60 * k, dot[1] - town[1].shape[0] / 2, (closeness - 0.6) / 0.4)
        cover = card_cover[:, :, None].astype(np.float32) / 255.0
        return (frame * (1 - cover) + card * cover).astype(np.uint8)

    def fill_report(path: Path) -> None:
        report.update({"path": str(path), "day": day, "style": "position", "title": title, "clock": time_words, "date": date_words, "place": place,
                       "at": [round(at[0], 5), round(at[1], 5)], "seconds": round(length, 3), "frames": frame_count,
                       "label_end": math.floor(frame_count / float(FOOTAGE_RATE) * 1000) / 1000, "final_view_lat": POS_FINAL_LAT,
                       "layers": {layer["name"]: layer["report"] for layer in layers}, "card": [card_x, card_y, card_w, card_h]})

    if still is not None:
        picture = Path(still_path or target.with_suffix(".png"))
        picture.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(picture), draw(still * length))
        fill_report(picture)
        return picture

    from route_animation.audio_bed import decode, lufs
    from route_animation.audio_bed import bed

    target = target if force else style.next_free(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    rate = f"{FOOTAGE_RATE.numerator}/{FOOTAGE_RATE.denominator}"
    with tempfile.TemporaryDirectory() as folder:
        wave = bed(length, Path(folder) / "bed.wav", source=bed_source, fade_in_s=0.08, fade_out_s=0.08)
        report["sound"] = {"from": str(bed_source) if bed_source else "the committed riding loop", "lufs": lufs(decode(wave)[: int(length * 48000)])}
        command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", rate, "-i", "-", "-i", str(wave),
                   "-map", "0:v:0", "-map", "1:a:0", "-shortest", "-vf", f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{REC709}", "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
                   "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                   "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-r", rate, str(target)]
        encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
        for number in range(frame_count):
            encoder.stdin.write(draw(number / float(FOOTAGE_RATE)).tobytes())
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise RuntimeError(f"ffmpeg could not write {target}")
    fill_report(target)
    # The report beside the clip says which map it is: the build holds a later day's opening map to this one.
    target.with_suffix(".json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.day_map", description="The opening map of a later day, at most 6 s. Touches the network only "
                                     "for close-up map tiles that are not on disk (never with --offline).")
    parser.add_argument("--day", type=int, required=True, help="the day of the tour")
    parser.add_argument("--out", required=True, help="the mp4 to write. Never written over: if it exists the next free letter is used and printed")
    parser.add_argument("--title", default=None, help='default: the day in words ("DAY TWO")')
    parser.add_argument("--start-label", default=None, help='the town the day starts in ("FERNIE, BRITISH COLUMBIA"); default: labels.json')
    parser.add_argument("--end-label", default=None, help="the town it ends in, when it is known")
    parser.add_argument("--seconds", type=float, default=DAY_MAP_MAX_S, help=f"at most {DAY_MAP_MAX_S:g}")
    parser.add_argument("--bed", default=None, help="riding sound from the day (a wav or media file); default: the committed loop of riding sound")
    parser.add_argument("--assets", default=str(ROUTE_ASSETS), help="the folder with days.json, days_table.json and box.json")
    parser.add_argument("--base-picture", default=str(BASE_PICTURE), help="the whole-route map picture")
    parser.add_argument("--labels", default=str(LABELS), help="the names on the map: regions, the route's ends, each day's towns")
    parser.add_argument("--tiles", default=None, help="the map tile folder; default: data/tiles")
    parser.add_argument("--still", type=float, default=None, help="write one frame at this share of the clip (0 to 1)")
    parser.add_argument("--png", default=None)
    parser.add_argument("--offline", action="store_true", help="never fetch a map tile: use the best zoom that is whole on disk")
    parser.add_argument("--plain", action="store_true", help="allow a close-up with no tile map (for a look; not for a timeline)")
    parser.add_argument("--force", action="store_true", help="write over --out (never for a file that is in a media pool)")
    parser.add_argument("--style", choices=("position", "route"), default="position",
                        help="position (the default, his note on TD-2 v1.4): the whole route, his dot, the clock, a zoom in on the spot; "
                             "route: the older card with today's stretch drawn in")
    parser.add_argument("--ride", default=None, help="the day's ride file: its start clock is the time on the position map")
    parser.add_argument("--clock", default=None, help='the start clock by hand, as route_data figures prints it ("2026-06-13 05:11 MDT")')
    parser.add_argument("--trip-before", type=float, default=None, help="the trip's miles ridden before today, by hand; default: the sum of the earlier days in days_table.json")
    parser.add_argument("--no-trip-total", action="store_true", help="leave the trip total off the card (the maps of Days 2 to 6 were made without it)")
    args = parser.parse_args(argv)
    labels = json.loads(Path(args.labels).read_text(encoding="utf-8")) if Path(args.labels).exists() else {}
    report: dict[str, Any] = {}
    if args.style == "position":
        clock = args.clock
        if not clock:
            if not args.ride:
                parser.error("the position map needs the clock: --ride <ride file> or --clock")
            from route_animation.route_data import figures

            clock = figures(args.ride)["start"]["clock"]
        # The trip total is on every opening map unless it is told off (his note of 2026-12-09).
        trip_before = None
        if not args.no_trip_total:
            try:
                trip_before = args.trip_before if args.trip_before is not None else trip_miles_before(args.day, load_days(args.assets)[1])
            except ValueError as problem:
                parser.error(f"{problem}, or --no-trip-total")
        render_position_map(args.day, args.out, clock=clock, place=args.start_label, trip_before_mi=trip_before, title=args.title, assets=args.assets, base_picture=args.base_picture,
                            labels=labels, seconds=args.seconds, tiles=args.tiles, network=not args.offline, plain=args.plain, bed_source=args.bed,
                            still=args.still, still_path=args.png, force=args.force, report=report)
        json.dump(report, sys.stdout, indent=1)
        sys.stdout.write("\n")
        return 0
    render_day_map(args.day, args.out, title=args.title, assets=args.assets, base_picture=args.base_picture, labels=labels, start_label=args.start_label,
                   end_label=args.end_label, seconds=args.seconds, tiles=args.tiles, network=not args.offline, plain=args.plain, bed_source=args.bed,
                   still=args.still, still_path=args.png, force=args.force, report=report)
    json.dump(report, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
