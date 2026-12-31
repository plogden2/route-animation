"""A detour shown on a close map: where he left the route, the loop he rode, and the same point again.

Patrick, on TD-9: "After the reroute phone issue have a [voice-over] that says I had to ride back on all of the rough
two track to get back to the exact point I left the route and show the route animation zoomed in on it so people
believe me." A Tour Divide rider who leaves the route has to join it again where he left it; this clip is the proof.

The route is a calm grey line from the first frame. His dot leaves it, the detour draws in orange behind the dot, even
by distance, and comes back to the point it left; then the dot goes on down the route in blue. Two names stand at
that one point: the clock he left it at and the clock he was back at it. A card top left counts the miles and the
minutes off the route as the dot rides.

```bash
python -m route_animation.detour_map --track W/route/track.json --out W/pictures/td9_detour.mp4
python -m route_animation.detour_map --track W/route/track.json --out x.mp4 --still 0.97 --png look.png   # one frame, share of the clip
```

The detour is found on the track (`detours`): the earliest row he later came back to within `WITHIN_M` with more than
`RODE_KM` ridden between, and the latest row that came back to it. `--from-row` and `--to-row` give it by hand.

In `route_style`, as `day_map` (whose text, card, line and dot it draws with): 3840x2160, 29.97, an off-white card,
Impact figures, Arial Black names in ink with a white halo, a bed of riding sound. The map is OpenTopoMap tiles
(`data/tiles`; a missing tile is fetched unless `--offline`), at up to zoom 17 because the view is a few km across.

The file named by `--out` is never written over: if it exists the next free letter is used and the path printed. A
`.json` beside the clip says what was drawn and its `label_end`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from route_animation import route_card
from route_animation import route_style as style
from route_animation.day_map import CARD_AT, CARD_PAD, PUSH, ROUTE_GAP, TRIP_PX, _dot, _line, plate, put, text_patch
from route_animation.audio_bed import REC709
from route_animation.route_card import KM_PER_MILE, LOCAL_UTC_OFFSET_H, basemap, tile_summary
from route_animation.style_constants import EXPORT_SIZE, FOOTAGE_RATE

# The finder: two rows this near each other with this much ridden between them are a place he came back to.
WITHIN_M = 12.0
RODE_KM = 0.8
STOOD_M = 0.5         # a row less than this on from the last one kept is him standing: passed over by the finder
# The view: the loop and this much of the route before and after it, this share of the frame clear at every edge.
LEAD_KM = 0.5
PAD = 0.07
# Seconds of the clip: the dot leaves here, and is back this long before the end.
DRAW_FROM_S = 0.6
BACK_S = 1.6
AFTER_KM = 0.35       # how far down the route the dot goes in what is left
MIN_S, MAX_S, DEFAULT_S = 6.0, 12.0, 9.0
# OpenTopoMap's top zoom, and the most tiles one view may take (a 4 km view at zoom 17).
CLOSE_ZOOM = 17
CLOSE_TILES = 240
HEADING = "OFF ROUTE"
NAME_PX = (64, 54, 46)  # the names at the point, on a 3840 frame: the largest that finds a free place
GRID = 480              # the names are placed on a grid this many cells across


# --------------------------------------------------------------------------
# The detour on the track


def detours(track: Sequence[dict[str, float]], *, within_m: float = WITHIN_M, rode_km: float = RODE_KM) -> list[dict[str, Any]]:
    """Every place he left and came back to, in the order of the day: ``{"left": row, "back": row, "km": ridden between}``.

    Two rows count as one place when they are within ``within_m`` of each other with more than ``rode_km`` ridden
    between them. ``left`` is the earliest such row of a loop and ``back`` the latest row that came back to it, so the
    loop is everything he rode off the route. Loops that overlap are one. `route_card.backtracks` looks 400 rows
    back, for a missed turn; this one looks at the whole day, for a detour of half an hour.
    """
    from scipy.spatial import cKDTree

    if len(track) < 3:
        return []
    km = np.array([row["km"] for row in track], dtype=float)
    lat = np.array([row["lat"] for row in track], dtype=float)
    lon = np.array([row["lon"] for row in track], dtype=float)
    spots = np.stack([lon * 111200.0 * math.cos(math.radians(float(lat.mean()))), lat * 111200.0], axis=1)
    kept = [0]
    for index in range(1, len(track)):  # a stand of an hour is thousands of rows in one place: one is enough
        if (km[index] - km[kept[-1]]) * 1000.0 >= STOOD_M:
            kept.append(index)
    rows = np.array(kept)
    pairs = cKDTree(spots[rows]).query_pairs(within_m, output_type="ndarray")
    if not len(pairs):
        return []
    first, second = rows[pairs.min(axis=1)], rows[pairs.max(axis=1)]
    far = km[second] - km[first] > rode_km
    first, second = first[far], second[far]
    order = np.argsort(first, kind="stable")
    loops: list[dict[str, Any]] = []
    for a, b in zip(first[order].tolist(), second[order].tolist()):
        if loops and a <= loops[-1]["reach"]:
            loop = loops[-1]
            loop["reach"] = max(loop["reach"], b)
            if a == loop["left"]:
                loop["back"] = max(loop["back"], b)
        else:
            loops.append({"left": a, "back": b, "reach": b})
    return [{"left": loop["left"], "back": loop["back"], "km": round(float(km[loop["back"]] - km[loop["left"]]), 3)} for loop in loops]


def find_detour(track: Sequence[dict[str, float]], *, within_m: float = WITHIN_M, rode_km: float = RODE_KM) -> dict[str, Any] | None:
    """The day's detour: the longest loop of `detours`, None when he never came back to a place."""
    found = detours(track, within_m=within_m, rode_km=rode_km)
    return max(found, key=lambda loop: loop["km"]) if found else None


def clock(unix: float, utc_offset_h: float = LOCAL_UTC_OFFSET_H) -> str:
    """A track row's time on his clock, as a name on the map says it: "12:40", "13:05"."""
    return (dt.datetime.fromtimestamp(float(unix), dt.timezone.utc) + dt.timedelta(hours=utc_offset_h)).strftime("%H:%M")


def miles_words(km: float) -> str:
    return f"{km / KM_PER_MILE:.1f} MILES"


def minutes_words(seconds: float) -> str:
    return f"{int(round(seconds / 60.0))} MIN"


def detour_facts(track: Sequence[dict[str, float]], left: int, back: int, *, utc_offset_h: float = LOCAL_UTC_OFFSET_H) -> dict[str, Any]:
    """The detour between two rows in figures: the rows, the clocks, the km, miles and minutes off the route, and how
    far apart the two ends are on the ground."""
    if not 0 <= left < back < len(track):
        raise ValueError(f"no detour from row {left} to row {back} on a track of {len(track)} rows")
    a, b = track[left], track[back]
    km = float(b["km"] - a["km"])
    seconds = float(b["unix"] - a["unix"]) if "unix" in a and "unix" in b else float(b["t"] - a["t"])
    squeeze = math.cos(math.radians(a["lat"]))
    far = max(range(left, back + 1), key=lambda i: math.hypot((track[i]["lat"] - a["lat"]) * 111200.0, (track[i]["lon"] - a["lon"]) * 111200.0 * squeeze))
    return {
        "left_row": left, "back_row": back, "far_row": far,
        "left_clock": clock(a["unix"], utc_offset_h) if "unix" in a else None, "back_clock": clock(b["unix"], utc_offset_h) if "unix" in b else None,
        "left_km": round(float(a["km"]), 2), "back_km": round(float(b["km"]), 2), "km": round(km, 3), "miles": round(km / KM_PER_MILE, 3),
        "off_route_s": round(seconds), "minutes": round(seconds / 60.0, 2), "card_reads": [miles_words(km), minutes_words(seconds)],
        "ends_apart_m": round(math.hypot((b["lat"] - a["lat"]) * 111200.0, (b["lon"] - a["lon"]) * 111200.0 * squeeze), 1),
        "at": [round(float(a["lon"]), 6), round(float(a["lat"]), 6)],
    }


# --------------------------------------------------------------------------
# The view and the clock of the clip


def view_box(points: Sequence[Sequence[float]], aspect: float, *, keep_out: tuple[float, float] | None = None, pad: float = PAD) -> tuple[float, float, float, float]:
    """West, east, south, north of the view that holds ``points`` (lon, lat) in true shape at their latitude.

    ``pad`` of the frame stays clear at every edge. ``keep_out`` is the share of the frame's width and of its height
    that the card in the top left corner takes: when a point would fall under the card the points are fitted beside
    it or below it instead, whichever is the closer view.
    """
    rows = np.array(points, dtype=float).reshape(-1, 2)
    lon, lat = rows[:, 0], rows[:, 1]
    squeeze = math.cos(math.radians(float(lat.max() + lat.min()) / 2))
    wide = max(float(lon.max() - lon.min()) * squeeze, 1e-6)   # both in degrees of latitude
    tall = max(float(lat.max() - lat.min()), 1e-6)

    def fit(left: float, top: float) -> tuple[float, float, float, float]:
        """The view with the points centred in the part of the frame from (left, top) to the padded far corner."""
        lat_span = max(wide / ((1 - pad - left) * aspect), tall / (1 - pad - top))
        lon_span = lat_span * aspect / squeeze
        west = float(lon.max() + lon.min()) / 2 - (left + 1 - pad) / 2 * lon_span
        north = float(lat.max() + lat.min()) / 2 + (top + 1 - pad) / 2 * lat_span
        return west, west + lon_span, north - lat_span, north

    whole = fit(pad, pad)
    if keep_out is None:
        return whole
    under = ((lon - whole[0]) / (whole[1] - whole[0]) < keep_out[0]) & ((whole[3] - lat) / (whole[3] - whole[2]) < keep_out[1])
    if not under.any():
        return whole
    beside, below = fit(keep_out[0], pad), fit(pad, keep_out[1])
    return beside if beside[3] - beside[2] <= below[3] - below[2] else below


def pushed(view: Sequence[float], zoom: float) -> tuple[float, float, float, float]:
    """A view narrowed about its centre: the slow push in."""
    west, east, south, north = view
    half_w, half_h = (east - west) / 2 / zoom, (north - south) / 2 / zoom
    return (west + east) / 2 - half_w, (west + east) / 2 + half_w, (south + north) / 2 - half_h, (south + north) / 2 + half_h


def progress(t: float, length: float) -> tuple[float, float]:
    """At clip time ``t``: the share of the detour ridden, and the share of the short way on down the route after it.

    The detour runs even by distance from `DRAW_FROM_S` to `BACK_S` before the end; what is left of the clip takes
    the dot on down the route, slowing, so the last frames still move.
    """
    off = min(1.0, max(0.0, (t - DRAW_FROM_S) / max(0.1, length - DRAW_FROM_S - BACK_S)))
    rest = min(1.0, max(0.0, (t - (length - BACK_S)) / BACK_S))
    return off, 1.0 - (1.0 - rest) ** 2


def label_spot(size: tuple[int, int], at: Sequence[float], blocked: np.ndarray, *, prefer: tuple[int, int] = (-1, -1), gap: float = 6.0) -> tuple[int, int] | None:
    """Where a name of ``size`` (w, h) goes by the point ``at``: the top left of the free place nearest the point.

    All in cells of ``blocked``, a grid that is True where a line, the card, the frame's edge or another name is. The
    name stays ``gap`` clear of the point. ``prefer`` is the side it would rather be on (-1, -1 is left and above):
    a place on the other side counts as two gaps farther for each of left-right and above-below. None when no place
    is free.
    """
    w, h = int(size[0]), int(size[1])
    rows, cols = blocked.shape
    if w > cols or h > rows:
        return None
    total = np.zeros((rows + 1, cols + 1), dtype=np.int64)
    total[1:, 1:] = np.cumsum(np.cumsum(blocked.astype(np.int64), axis=0), axis=1)
    taken = total[h:, w:] - total[:-h, w:] - total[h:, :-w] + total[:-h, :-w]   # blocked cells under a box at each top left
    x0, y0 = np.meshgrid(np.arange(cols - w + 1), np.arange(rows - h + 1))
    dx = np.maximum(np.maximum(x0 - at[0], at[0] - (x0 + w)), 0.0)
    dy = np.maximum(np.maximum(y0 - at[1], at[1] - (y0 + h)), 0.0)
    apart = np.hypot(dx, dy)
    wrong = ((x0 + w / 2 - at[0]) * prefer[0] < 0).astype(float) + ((y0 + h / 2 - at[1]) * prefer[1] < 0).astype(float)
    # Of places as near as each other, the one that sits squarely on the preferred side: its inner corner at the point.
    corner = np.hypot(x0 + (w if prefer[0] < 0 else 0) - at[0], y0 + (h if prefer[1] < 0 else 0) - at[1])
    cost = np.where((taken == 0) & (apart >= gap), apart + wrong * 2 * gap + corner * 1e-3, np.inf)
    best = int(np.argmin(cost))
    if not np.isfinite(cost.flat[best]):
        return None
    return int(x0.flat[best]), int(y0.flat[best])


# --------------------------------------------------------------------------
# The picture


def close_basemap(west: float, east: float, south: float, north: float, pixels: int, tiles: Path | str | None, *, network: bool, report: dict[str, Any]) -> Any:
    """`route_card.basemap` for a view a few km across.

    A route card is never closer than zoom 15, which here would be a map enlarged five times. OpenTopoMap goes to
    `CLOSE_ZOOM`, so the cap is raised for this one call and put back; offline, the best lower zoom that is whole on
    disk is used, as for any card.
    """
    cap = route_card.MAX_ZOOM
    route_card.MAX_ZOOM = max(cap, CLOSE_ZOOM)
    try:
        return basemap(west, east, south, north, pixels, tiles, network=network, max_tiles=CLOSE_TILES, report=report)
    finally:
        route_card.MAX_ZOOM = cap


def _crop(picture: np.ndarray, pic_box: Sequence[float], view: Sequence[float], size: tuple[int, int]) -> np.ndarray:
    """The view cut out of a picture that spans ``pic_box`` (lon and lat linear across it), at the frame's size."""
    import cv2

    p_west, p_east, p_south, p_north = pic_box
    v_west, v_east, v_south, v_north = view
    width, height = size
    h, w = picture.shape[:2]
    sx, sy = w / (p_east - p_west), h / (p_north - p_south)
    matrix = np.array([[(v_east - v_west) * sx / width, 0, (v_west - p_west) * sx], [0, (v_north - v_south) * sy / height, (p_north - v_north) * sy]], dtype=np.float64)
    return cv2.warpAffine(picture, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def render_detour_map(
    track: Sequence[dict[str, float]],
    target: Path | str,
    *,
    left: int | None = None,
    back: int | None = None,
    heading: str = HEADING,
    utc_offset_h: float = LOCAL_UTC_OFFSET_H,
    seconds: float = DEFAULT_S,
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
    """Render the detour's map, or one still of it, and return the file written.

    ``left`` and ``back`` are the track rows he left the route at and was back at; without them the day's detour is
    found (`find_detour`). ``plain`` allows a flat page when no map tiles can be had: for a look and for tests, not
    for a timeline. ``report`` is filled with what was drawn. A clip is `MIN_S` to `MAX_S` long.
    """
    import cv2

    if not MIN_S - 1e-6 <= seconds <= MAX_S + 1e-6:
        raise ValueError(f"a detour's map is {MIN_S:g} to {MAX_S:g} s")
    report = report if report is not None else {}
    target = Path(target)
    if left is None or back is None:
        if left is not None or back is not None:
            raise ValueError("give both rows of the detour, or neither")
        found = find_detour(track)
        if found is None:
            raise RuntimeError(f"no detour on this track: he never came back within {WITHIN_M:g} m of a place with more than {RODE_KM:g} km ridden between. "
                               "Give the rows with --from-row and --to-row.")
        left, back = found["left"], found["back"]
    facts = detour_facts(track, left, back, utc_offset_h=utc_offset_h)
    width, height = size
    k = width / 3840.0
    aspect = width / height
    blue, grey, ink, orange = style.bgr(style.BLUE), style.bgr(style.AHEAD), style.bgr(style.INK), style.bgr(style.ORANGE)

    km = np.array([row["km"] for row in track], dtype=float)
    spots = np.array([[row["lon"], row["lat"]] for row in track], dtype=float)
    clocks = np.array([row.get("unix", row["t"]) for row in track], dtype=float)
    loop, loop_km, loop_s = spots[left : back + 1], km[left : back + 1] - km[left], clocks[left : back + 1] - clocks[left]
    lead_in = int(np.searchsorted(km, km[left] - LEAD_KM))
    lead_out = min(len(track) - 1, int(np.searchsorted(km, km[back] + LEAD_KM)))

    # ---- the card: what it is, then the miles and the minutes off the route so far
    pad = round(CARD_PAD * k)
    widest = max("0123456789", key=lambda digit: text_patch(digit * 4, round(210 * k), style.HEADING, style.INK, halo=False)[1].shape[1])
    miles_end, minutes_end = facts["card_reads"]
    head = text_patch(heading, round(150 * k), style.HEADING, style.INK, halo=False)
    roomy = [text_patch(re.sub(r"\d", widest, words), round(px * k), style.HEADING, style.INK, halo=False) for words, px in ((miles_end, 210), (minutes_end, TRIP_PX))]
    card_x, card_y = round(CARD_AT[0] * k), round(CARD_AT[1] * k)
    card_w = max(patch[1].shape[1] for patch in (head, *roomy)) + 2 * pad
    rule_y = card_y + pad + head[1].shape[0] + round(22 * k)
    miles_y = rule_y + round(34 * k)
    minutes_y = miles_y + roomy[0][1].shape[0] + round(18 * k)
    card_h = minutes_y + roomy[1][1].shape[0] + pad - card_y

    # ---- the view: the loop with a stretch of the route each side, clear of the card
    gap = ROUTE_GAP * k
    view0 = view_box(spots[lead_in : lead_out + 1], aspect, keep_out=((card_x + card_w + gap) / width, (card_y + card_h + gap) / height))
    view1 = pushed(view0, 1.0 + PUSH)
    map_report: dict[str, Any] = {}
    close = close_basemap(*view0, width, tiles, network=network, report=map_report)
    if close is None:
        if not plain:
            raise RuntimeError(f"no map picture for the detour: {len(map_report.get('missing', []))} tiles of zoom {map_report.get('zoom_wanted')} are not in "
                               f"{map_report.get('tiles')}. Run once with the network, or pass --plain.")
        base = np.full((height, width, 3), style.bgr("#cfc8b8"), dtype=np.uint8)
    else:
        base = cv2.cvtColor(cv2.resize(np.ascontiguousarray(close[:, :, :3]), (width, height), interpolation=cv2.INTER_LANCZOS4), cv2.COLOR_RGB2BGR)

    def to_view(points: Any, view: Sequence[float]) -> np.ndarray:
        rows = np.array(points, dtype=float).reshape(-1, 2)
        return np.stack([(rows[:, 0] - view[0]) / (view[1] - view[0]) * width, (view[3] - rows[:, 1]) / (view[3] - view[2]) * height], axis=1)

    # The route is his ride up to the point and on from it, as far as the frame could ever show.
    reach_km = math.hypot((view0[1] - view0[0]) * math.cos(math.radians(view0[2])), view0[3] - view0[2]) * 111.2
    before = spots[int(np.searchsorted(km, km[left] - reach_km)) : left + 1]
    after = spots[back : int(np.searchsorted(km, km[back] + reach_km)) + 1]
    after_km = km[back : back + len(after)] - km[back]
    route = np.concatenate([before, after])
    here = loop[0]

    # ---- the two names at the one point, each in a free place: not on a line, the card or the other name
    names = [f"LEFT THE ROUTE {facts['left_clock']}", f"BACK AT THE SAME POINT {facts['back_clock']}"] if facts["left_clock"] else ["LEFT THE ROUTE", "BACK AT THE SAME POINT"]
    cell = width / GRID
    grid_h = round(height / cell)

    def blocked_grid() -> np.ndarray:
        grid = np.zeros((grid_h, GRID), dtype=np.uint8)
        thick = max(1, round((30 + 2 * 26) * k / cell))
        for points in (route, loop):
            cv2.polylines(grid, [np.round(to_view(points, view1) / cell).astype(np.int32).reshape(-1, 1, 2)], False, 1, thick)
        edge = max(1, round(70 * k / cell))
        grid[:edge], grid[-edge:], grid[:, :edge], grid[:, -edge:] = 1, 1, 1, 1
        air = round(40 * k)
        grid[max(0, int((card_y - air) / cell)) : math.ceil((card_y + card_h + air) / cell), max(0, int((card_x - air) / cell)) : math.ceil((card_x + card_w + air) / cell)] = 1
        return grid

    def place(name_px: int) -> list[tuple[float, float]] | None:
        """Each name's top left as an offset from the point, in pixels; None when one of them finds no place."""
        grid = blocked_grid()
        at = to_view([here], view1)[0] / cell
        offsets = []
        for words, prefer in zip(names, ((-1, -1), (1, 1))):
            patch = text_patch(words, round(name_px * k))
            box_w, box_h = math.ceil(patch[1].shape[1] / cell) + 2, math.ceil(patch[1].shape[0] / cell) + 2
            spot = label_spot((box_w, box_h), at, grid.astype(bool), prefer=prefer, gap=62 * k / cell)
            if spot is None:
                return None
            grid[spot[1] : spot[1] + box_h, spot[0] : spot[0] + box_w] = 1
            offsets.append(((spot[0] + 1 - at[0]) * cell, (spot[1] + 1 - at[1]) * cell))
        return offsets

    name_px, name_at = NAME_PX[-1], None
    for candidate in NAME_PX:
        name_at = place(candidate)
        if name_at is not None:
            name_px = candidate
            break
    if name_at is None:  # no free place at any size: beside the point all the same, one above left and one below right
        small = [text_patch(words, round(name_px * k)) for words in names]
        name_at = [(-70 * k - small[0][1].shape[1], -70 * k - small[0][1].shape[0]), (70 * k, 70 * k)]
    name_patches = [text_patch(words, round(name_px * k)) for words in names]

    frame_count = max(2, int(math.floor(seconds * float(FOOTAGE_RATE) + 1e-6)))  # whole frames, never over the length asked for
    length = frame_count / float(FOOTAGE_RATE)

    def head_of(points: np.ndarray, along: np.ndarray, at_km: float) -> tuple[np.ndarray, int]:
        """The stretch of a line ridden up to a distance, ending at the dot, and the last row behind the dot."""
        count = int(np.searchsorted(along, at_km, side="right"))
        if count >= len(points):
            return points, len(points) - 1
        span = along[count] - along[count - 1]
        share = 0.0 if span <= 0 else (at_km - along[count - 1]) / span
        return np.concatenate([points[:count], [points[count - 1] + (points[count] - points[count - 1]) * share]]), count - 1

    def draw(t: float) -> np.ndarray:
        off, on = progress(t, length)
        view = pushed(view0, 1.0 + PUSH * min(1.0, max(0.0, t / max(1e-6, length))))
        frame = _crop(base, view0, view, (width, height))
        _line(frame, to_view(route, view), grey, 14 * k, casing=26 * k)
        point = to_view([here], view)[0]
        dot, dot_color, row = point, blue, 0
        if off > 0:
            ridden, row = head_of(loop, loop_km, off * float(loop_km[-1]))
            ridden = to_view(ridden, view)
            _line(frame, ridden, orange, 18 * k, casing=30 * k)
            dot, dot_color = ridden[-1], orange
        if on > 0:
            onward = to_view(head_of(after, after_km, on * min(AFTER_KM, float(after_km[-1])))[0], view)
            _line(frame, onward, blue, 18 * k, casing=30 * k)
            dot, dot_color = onward[-1], blue
        _dot(frame, point, 17 * k, ink)   # the point he left the route at, there the whole clip
        for patch, (dx, dy), shown in zip(name_patches, name_at, (min(1.0, max(0.0, (t - DRAW_FROM_S) / 0.3)), min(1.0, max(0.0, (t - (length - BACK_S)) / 0.3)))):
            put(frame, patch, point[0] + dx, point[1] + dy, shown)
        _dot(frame, dot, 30 * k, dot_color, ring=dot_color)
        plate(frame, card_x, card_y, card_w, card_h, k)
        put(frame, head, card_x + pad, card_y + pad)
        frame[rule_y : rule_y + max(1, round(4 * k)), card_x + pad : card_x + card_w - pad] = ink
        put(frame, text_patch(miles_words(float(loop_km[row])) if off < 1 else miles_end, round(210 * k), style.HEADING, style.INK, halo=False), card_x + pad, miles_y)
        put(frame, text_patch(minutes_words(float(loop_s[row])) if off < 1 else minutes_end, round(TRIP_PX * k), style.HEADING, style.ORANGE, halo=False), card_x + pad, minutes_y)
        return frame

    def fill_report(path: Path) -> None:
        report.update({"path": str(path), "style": "detour", "heading": heading, **facts, "names": names, "name_px": name_px,
                       "names_at": [[round(dx), round(dy)] for dx, dy in name_at], "seconds": round(length, 3), "frames": frame_count,
                       "label_end": math.floor(frame_count / float(FOOTAGE_RATE) * 1000) / 1000, "back_at_s": round(length - BACK_S, 3),
                       "view": [round(value, 6) for value in view0], "view_km": [round((view0[1] - view0[0]) * math.cos(math.radians((view0[2] + view0[3]) / 2)) * 111.2, 2),
                                                                                 round((view0[3] - view0[2]) * 111.2, 2)],
                       "map": "plain" if close is None else tile_summary(map_report), "card": [card_x, card_y, card_w, card_h]})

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
    target.with_suffix(".json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return target


def load_rows(path: Path | str) -> list[dict[str, float]]:
    """A track: the day's `track.json` (a list of rows), or a ride file."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    return route_card.load_track(path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.detour_map", description="A detour on a close map: where he left the route, the loop he rode, the same "
                                     "point again. Touches the network only for map tiles that are not on disk (never with --offline).")
    parser.add_argument("--track", required=True, help="the day's track.json (route_card track), or its ride file")
    parser.add_argument("--out", required=True, help="the mp4 to write. Never written over: if it exists the next free letter is used and printed")
    parser.add_argument("--seconds", type=float, default=DEFAULT_S, help=f"{MIN_S:g} to {MAX_S:g}; default {DEFAULT_S:g}")
    parser.add_argument("--from-row", type=int, default=None, help="the track row he left the route at; default: found on the track")
    parser.add_argument("--to-row", type=int, default=None, help="the track row he was back at that point")
    parser.add_argument("--utc-offset", type=float, default=LOCAL_UTC_OFFSET_H, help="hours from UTC to his clock, for the two times on the map")
    parser.add_argument("--heading", default=HEADING, help=f'the card\'s heading; default "{HEADING}"')
    parser.add_argument("--bed", default=None, help="riding sound from the day (a wav or media file); default: the committed loop of riding sound")
    parser.add_argument("--tiles", default=None, help="the map tile folder; default: data/tiles")
    parser.add_argument("--still", type=float, default=None, help="write one frame at this share of the clip (0 to 1)")
    parser.add_argument("--png", default=None)
    parser.add_argument("--offline", action="store_true", help="never fetch a map tile: use the best zoom that is whole on disk")
    parser.add_argument("--plain", action="store_true", help="allow a flat page when no map tiles can be had (for a look; not for a timeline)")
    parser.add_argument("--force", action="store_true", help="write over --out (never for a file that is in a media pool)")
    args = parser.parse_args(argv)
    if (args.from_row is None) != (args.to_row is None):
        parser.error("--from-row and --to-row go together")
    track = load_rows(args.track)
    report: dict[str, Any] = {}
    if args.from_row is None:
        report["found"] = detours(track)
    try:
        render_detour_map(track, args.out, left=args.from_row, back=args.to_row, heading=args.heading, utc_offset_h=args.utc_offset, seconds=args.seconds, tiles=args.tiles,
                          network=not args.offline, plain=args.plain, bed_source=args.bed, still=args.still, still_path=args.png, force=args.force, report=report)
    except (ValueError, RuntimeError) as problem:
        parser.error(str(problem))
    json.dump(report, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
