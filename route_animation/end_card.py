"""The closing card of a day: the whole day's route, drawn once, with the day's figures counting up beside it.

Off-white card in the bike pages' type (Impact, Arial Black, Georgia) over the route map, a minimap of the whole
route in the upper right, and the day's elevation along the bottom. The card and the minimap are placed so the day's
route never runs under them: the map window is searched for a position that leaves both clear.

```bash
python -m route_animation.end_card --day 2 --track W/route/track.json --field W/riders/field.json --bed W/src48k.wav --out W/pictures/td2_end.mp4
python -m route_animation.end_card --day 2 --ride "E:/TD Ride Files/td_day_2.fit" --out W/pictures/td2_end.mp4      # no track.json yet: reads the ride file
python -m route_animation.end_card --day 2 --track W/route/track.json --to-km 188.8 --seconds 8 --out W/pictures/td2_resupply.mp4   # a mid-day resupply card
python -m route_animation.end_card ... --still 1.0 --png frame.png     # one frame, share of the drawing done (0 to 1)
```

What it reads, and where each comes from:

- the track: `route_card track` (or `--ride`). The count stops where the riding stops (`route_card.count_end`), or at
  `--end-km`; the figures are `route_card.figures_at`, the same ones `route_data figures` prints for the title.
- towns and borders: `map_features.json` beside the track (`route_card places` fetches it once). Without it the
  borders are the committed Natural Earth lines (`assets/route/borders.json`, coarser) and no town is named.
- the map: OpenTopoMap tiles in `data/tiles`. A missing tile is fetched; with `--offline`, or when the server does not
  answer, the best zoom that is whole on disk is used. With no map at all the render fails unless `--plain`.
- the minimap: `assets/route/days.json` and `box.json`, and `data/route/basemap.png` (`route_data build`).
- the sound: `--bed`, riding sound from the day; left out, the committed loop of riding sound. Never silence.
- the trip total (an end-of-day card of a later day): the earlier days' miles from `days_table.json` beside `--days`,
  plus the day's own as they count up; `--trip-before` gives them by hand, `--no-trip-total` leaves the row off.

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

from route_animation.route_style import AHEAD, BAND_TOP, BLUE, FONTS, GREY, INK, ORANGE, PAGE, SAND, STOP_PLACE_KM, day_title, next_free, stop_title
from route_animation.riders import Field, load_field, ordinal
from route_animation.route_card import (DATA, KM_PER_MILE, ROUTE_ASSETS, TILE_CREDIT, _ease, arrival, at_km, basemap, climb_m, count_end, figures_at, load_track,
                                   moving_curve, tile_folder, tile_summary)
from route_animation.audio_bed import REC709, talk_spans
from route_animation.style_constants import END_CARD_S

SIZE = (3840, 2160)
FPS = "30000/1001"
SECONDS = END_CARD_S  # Patrick slowed the 14 s card to this by hand (2026-11-22)
LEAD_SHARE = 0.0    # the drawing starts on the first frame: he cut the opening hold
DRAW_SHARE = 0.91   # and ends 1.8 s before the clip does: the finished map holds, then a straight cut
SOUND_FADE_S = 0.08  # the bed's last frames only, against a click. The picture does not fade (Patrick, 2026-11-28: "No fade")
PLACE_PT = 75.0    # the place figure, in points on a 3840 frame
POP_FRAMES = 6     # the figure swells for this many frames when the place changes
PLACE_HOLD_MI = 5.0  # the place stops changing this many miles before the day's end: riders ahead who have stopped in town for the night were not passed
PLACE_FROM_MI = 5.0  # no place is shown before this many miles: the field has not spread out and few trackers have reported

# Figure fractions. The map fills everything above the elevation band.
CARD = (0.025, 0.700, 0.405, 0.980)  # x0, y0, x1, y1
TITLE_GAP = 0.012  # of the frame's width, between a place's name and the day beside it


def fitted_size(width: float, room: float, size: float) -> float:
    """The type size at which a title ``width`` wide at ``size`` fits in ``room``: its own size when it fits."""
    return size if width <= room or width <= 0.0 or room <= 0.0 else size * room / width


def _extent(figure: Any, text: Any) -> tuple[float, float]:
    """Where a drawn text starts and ends, as fractions of the frame's width."""
    box = text.get_window_extent(figure.canvas.get_renderer()).transformed(figure.transFigure.inverted())
    return float(box.x0), float(box.x1)
MINI = (0.735, 0.540, 0.975, 0.985)  # the minimap with its frame and label tab
PLACE = (0.020, BAND_TOP, 0.180, 0.360)  # the place held, bottom left of the map, when the field is drawn
MARGIN = 0.02
TRIP_ROW = 0.062   # the card is this much taller (a share of the frame's height) when the trip total is under the day's figures
TRIP_LABEL = "TRIP TOTAL"

DAYS = ROUTE_ASSETS / "days.json"
BASE_BOX = ROUTE_ASSETS / "box.json"
BORDERS = ROUTE_ASSETS / "borders.json"
BASE_PICTURE = DATA / "route" / "basemap.png"


def _font(name: str):
    from matplotlib import font_manager

    return font_manager.FontProperties(fname=str(FONTS / name))


def card_box(trip_total: bool = False) -> tuple[float, float, float, float]:
    """Where the card is: `CARD`, taller by `TRIP_ROW` at the bottom when it carries the trip total."""
    return (CARD[0], CARD[1] - TRIP_ROW, CARD[2], CARD[3]) if trip_total else CARD


def clear_window(lat, lon, squeeze: float, aspect: float, also: Sequence[tuple[float, float, float, float]] = (),
                 card: tuple[float, float, float, float] = CARD) -> tuple[float, float, float, float, float]:
    """Centre and half sizes of the map window that keep the route off the card, the minimap and the band.

    Returns (middle_lat, middle_lon, half_h, half_w, pad). The tightest padding with a clear position wins; within it
    the position closest to centred.
    """
    south, north, west, east = lat.min(), lat.max(), lon.min(), lon.max()
    blocked = [(card[0] - MARGIN, card[1] - MARGIN, card[2] + MARGIN, card[3] + MARGIN),
               (MINI[0] - MARGIN, MINI[1] - MARGIN, MINI[2] + MARGIN, MINI[3] + MARGIN), *also]
    for pad in (1.10, 1.18, 1.26, 1.36, 1.5, 1.7, 2.0):
        half_h = max((north - south) / 2 * pad, (east - west) / 2 * squeeze * pad / aspect, 0.02)
        half_w = half_h * aspect / squeeze
        best = None
        for shift_lon in np.linspace(-0.45, 0.45, 37) * half_w:
            for shift_lat in np.linspace(-0.12, 0.12, 9) * half_h:
                m_lat, m_lon = (south + north) / 2 + shift_lat, (west + east) / 2 + shift_lon
                x = (lon - (m_lon - half_w)) / (2 * half_w)
                y = BAND_TOP + (1 - BAND_TOP) * (lat - (m_lat - half_h)) / (2 * half_h)
                if x.min() < 0.03 or x.max() > 0.97 or y.min() < BAND_TOP + MARGIN or y.max() > 0.92:
                    continue
                if any(((x >= a) & (x <= c) & (y >= b) & (y <= d)).any() for a, b, c, d in blocked):
                    continue
                cost = abs(shift_lon / half_w) + abs(shift_lat / half_h)
                if best is None or cost < best[0]:
                    best = (cost, m_lat, m_lon)
        if best is not None:
            return best[1], best[2], half_h, half_w, pad
    raise RuntimeError("no map window keeps the route clear of the card and the minimap")


def border_lines(features: dict[str, Any], fallback: Path | str | None = BORDERS) -> tuple[list[Any], str]:
    """The borders to draw, and where they came from: the day's own map features, else the committed coarse lines."""
    if features.get("borders"):
        return features["borders"], "map_features"
    if fallback is not None and Path(fallback).exists():
        return json.loads(Path(fallback).read_text(encoding="utf-8"))["lines"], "natural_earth"
    return [], "none"


def place_near(features: dict[str, Any], point: dict[str, float], within_km: float = STOP_PLACE_KM) -> str | None:
    """The name of the town of ``map_features.json`` nearest ``point`` (a track row), when one is within ``within_km``."""
    best, near = None, within_km
    for place in features.get("places", []):
        away = math.hypot(place["lat"] - point["lat"], (place["lon"] - point["lon"]) * math.cos(math.radians(point["lat"]))) * 111.2
        if away <= near:
            best, near = place.get("name"), away
    return best


def render_end_card(
    track: list[dict[str, float]],
    features: dict[str, Any],
    target: Path | str,
    *,
    title: str,
    subtitle: str = "",
    tiles: Path | str | None = None,
    days: Path | str = DAYS,
    base_picture: Path | str = BASE_PICTURE,
    base_box: Path | str = BASE_BOX,
    seconds: float = SECONDS,
    hold_after_s: float = 0.0,
    still: float | None = None,
    still_path: Path | str | None = None,
    bed_source: Path | str | None = None,
    bed_avoid: Sequence[tuple[float, float]] | None = None,
    field: Field | None = None,
    hold_place_mi: float = PLACE_HOLD_MI,
    place_from_mi: float = PLACE_FROM_MI,
    end_km: float | None = None,
    to_km: float | None = None,
    trip_before_mi: float | None = None,
    size: tuple[int, int] = SIZE,
    network: bool = True,
    plain: bool = False,
    force: bool = False,
    report: dict[str, Any] | None = None,
) -> Path:
    """Render the card, or one still of it, and return the file written.

    ``title`` is the plain name of the day ("DAY TWO"); a mid-day card's is its place (``route_style.stop_title``),
    with the day as ``subtitle`` in smaller type. The count runs to ``end_km`` (default: where the riding
    stops, `route_card.count_end`); ``to_km`` makes it a mid-day card that stops at a resupply point, with the rest
    of the day's route left grey. ``field`` is a `riders.Field`: the other riders are drawn as small dots, the place
    held shows bottom left, and the drawing runs by the clock instead of by distance, so every rider moves at their
    own pace. ``bed_source`` is the riding sound laid under the whole card (see `inserts.bed`), from a stretch clear of
    ``bed_avoid`` (file seconds of its talk; None: the talk shots and words kept beside it, ``inserts.talk_beside``).

    ``trip_before_mi`` is the trip's miles ridden before this day (``route_data.trip_miles_before``): the card gets a
    row under the day's figures, "TRIP TOTAL" and the miles, counting up with the day's own (his note of 2026-12-09:
    the trip's total mileage on the start and the end animation). The card is `TRIP_ROW` taller for it and the map
    window keeps the route clear of the taller card. None leaves the card as the days up to Day Six have it.

    ``plain`` allows a card with no map picture behind the route; without it a missing map is an error, so a card on
    a bare background cannot reach a timeline unnoticed. ``report`` is filled with what was drawn: the title, the
    final figures, the map's zoom and missing tiles, where the borders came from, the sound's level.
    """
    import cv2
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patheffects as effects
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Rectangle

    report = report if report is not None else {}
    target = Path(target)
    width, height = size
    scale = width / 3840.0
    dpi = 200.0
    impact, black, georgia = _font("impact.ttf"), _font("ariblk.ttf"), _font("georgia.ttf")
    total_km = track[-1]["km"]
    stop = count_end(track)
    if to_km is not None:
        # A resupply card stops where he arrived at the store, not where the creeping distance reaches ``to_km``.
        came = arrival(track, float(to_km))
        end_km, why = came["km"], f"a mid-day card to km {float(to_km):.1f}: {came['why']}"
    elif end_km is not None:
        end_km, why = float(end_km), "given"
    else:
        end_km, why = stop["km"], stop["why"]
    if not 0.0 < end_km <= total_km + 1e-6:
        raise ValueError(f"the count cannot stop at km {end_km}: the day is {total_km:.1f} km")
    lat = np.array([row["lat"] for row in track])
    lon = np.array([row["lon"] for row in track])
    km = np.array([row["km"] for row in track])
    ele = np.array([row["ele"] for row in track])
    gained = climb_m(ele)
    rode = moving_curve(track)
    squeeze = math.cos(math.radians(float(lat.mean())))

    figure = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=PAGE)
    main = figure.add_axes([0.0, BAND_TOP, 1.0, 1.0 - BAND_TOP], facecolor="#cfc8b8")
    profile = figure.add_axes([0.045, 0.062, 0.91, 0.10], facecolor=PAGE)
    mini = figure.add_axes([MINI[0] + 0.005, MINI[1] + 0.045, MINI[2] - MINI[0] - 0.010, MINI[3] - MINI[1] - 0.050], facecolor=PAGE)

    # ---- the map window, kept clear of the card and the minimap
    aspect = (width * 1.0) / (height * (1.0 - BAND_TOP))
    card_at = card_box(trip_before_mi is not None)
    m_lat, m_lon, half_h, half_w, _pad = clear_window(lat, lon, squeeze, aspect, also=[PLACE] if field is not None else [], card=card_at)
    box = (m_lon - half_w, m_lon + half_w, m_lat - half_h, m_lat + half_h)
    main.set_xlim(box[0], box[1])
    main.set_ylim(box[2], box[3])
    main.set_axis_off()
    map_report: dict[str, Any] = {}
    topo = None if plain else basemap(box[0], box[1], box[2], box[3], width, tiles, network=network, report=map_report)
    if topo is None and not plain:
        plt.close(figure)
        raise RuntimeError(
            f"no map picture for the card: {len(map_report.get('missing', []))} tiles of zoom {map_report.get('zoom_wanted')} are not in "
            f"{map_report.get('tiles')} ({', '.join(map_report.get('missing', [])[:6])} ...). Run once with the network, or pass --plain for a card with no map."
        )
    if topo is not None:
        main.imshow(topo, extent=box, aspect="auto", interpolation="lanczos", zorder=0)
        main.set_xlim(box[0], box[1])
        main.set_ylim(box[2], box[3])
    halo = [effects.withStroke(linewidth=5 * scale, foreground="white")]
    # The state border, kept: a plain solid grey line.
    borders, borders_from = border_lines(features)
    for line in borders:
        points = np.array(line)
        main.plot(points[:, 1], points[:, 0], color=GREY, linewidth=3.2 * scale, zorder=2, solid_capstyle="round")
    if topo is not None:
        figure.text(0.995, BAND_TOP + 0.005, TILE_CREDIT, color="#202020", fontsize=8 * scale, ha="right", va="bottom", path_effects=halo, zorder=9)
    span_km = half_h * 2 * 111.2
    for place in features.get("places", []):
        if not (box[2] + half_h * 0.04 <= place["lat"] <= box[3] - half_h * 0.04 and box[0] + half_w * 0.04 <= place["lon"] <= box[1] - half_w * 0.04):
            continue
        if span_km > 60 and place["kind"] == "village":
            continue
        main.plot([place["lon"]], [place["lat"]], marker="o", markersize=7 * scale, color="#1a1a1a", markeredgecolor="white", zorder=3)
        main.annotate(place["name"], (place["lon"], place["lat"]), xytext=(14 * scale, 8 * scale), textcoords="offset points",
                      color="#1a1a1a", fontsize=13 * scale, zorder=3, path_effects=halo, fontproperties=black)
    main.plot(lon, lat, color=AHEAD, linewidth=5.0 * scale, zorder=4, solid_capstyle="round", solid_joinstyle="round",
              path_effects=[effects.withStroke(linewidth=9 * scale, foreground="white")])
    casing = [effects.withStroke(linewidth=13 * scale, foreground="white")]
    (done_line,) = main.plot([], [], color=BLUE, linewidth=9.0 * scale, zorder=5, solid_capstyle="round", solid_joinstyle="round", animated=True, path_effects=casing)
    (dot,) = main.plot([], [], marker="o", markersize=22 * scale, color="white", markeredgecolor=BLUE, markeredgewidth=6 * scale, zorder=6, animated=True)
    main.plot([track[0]["lon"]], [track[0]["lat"]], marker="o", markersize=12 * scale, color="white", markeredgecolor=BLUE, zorder=5)
    # The field: every other rider a small orange dot under the rider's own, and the place held in big figures.
    (others,) = main.plot([], [], linestyle="none", marker="o", markersize=7.0 * scale, color=ORANGE, markeredgecolor="white",
                          markeredgewidth=1.4 * scale, zorder=5.5, animated=True)
    seconds_at = np.array([row["t"] for row in track])
    outline = [effects.withStroke(linewidth=10 * scale, foreground=INK)]
    place_x, place_y = PLACE[0] + 0.012, BAND_TOP + 0.050
    place_number = figure.text(place_x, place_y, "", color="white", fontproperties=impact, fontsize=PLACE_PT * scale, va="baseline", animated=True, zorder=10, path_effects=outline)
    place_tail = figure.text(place_x, place_y, "", color=ORANGE, fontproperties=impact, fontsize=PLACE_PT * 0.42 * scale, va="baseline", animated=True, zorder=10, path_effects=outline)
    place_of = figure.text(place_x + 0.002, BAND_TOP + 0.022, "", color=INK, fontproperties=black, fontsize=13 * scale, va="baseline", animated=True, zorder=10, path_effects=halo)

    # ---- the minimap: the whole route, this day in blue
    every = json.loads(Path(days).read_text(encoding="utf-8"))
    route = np.array([point for key in sorted(every, key=int) for point in every[key]])  # lon, lat
    area = json.loads(Path(base_box).read_text(encoding="utf-8"))
    mini_px = ((MINI[2] - MINI[0] - 0.010) * width, (MINI[3] - MINI[1] - 0.050) * height)
    r_lat = float(route[:, 1].mean())
    d_lat = (route[:, 1].max() - route[:, 1].min()) * 1.10
    d_lon = d_lat * mini_px[0] / (mini_px[1] * math.cos(math.radians(r_lat)))
    c_lon, c_lat = (route[:, 0].max() + route[:, 0].min()) / 2, (route[:, 1].max() + route[:, 1].min()) / 2
    if Path(base_picture).exists():
        picture = cv2.cvtColor(cv2.imread(str(base_picture)), cv2.COLOR_BGR2RGB)
        mini.imshow(picture, extent=(area["west"], area["east"], area["south"], area["north"]), aspect="auto", interpolation="lanczos", zorder=0)
    elif not plain:
        plt.close(figure)
        raise RuntimeError(f"{base_picture} is missing: the whole-route map behind the minimap. Make it with `python -m route_animation.route_data build`, or pass --plain.")
    mini.set_xlim(c_lon - d_lon / 2, c_lon + d_lon / 2)
    mini.set_ylim(c_lat - d_lat / 2, c_lat + d_lat / 2)
    mini.plot(route[:, 0], route[:, 1], color=AHEAD, linewidth=3.6 * scale, zorder=2, solid_capstyle="round",
              path_effects=[effects.withStroke(linewidth=7 * scale, foreground="white")])
    (mini_done,) = mini.plot([], [], color=BLUE, linewidth=8.0 * scale, zorder=3, solid_capstyle="round", animated=True,
                             path_effects=[effects.withStroke(linewidth=13 * scale, foreground="white")])
    (mini_dot,) = mini.plot([], [], marker="o", markersize=13 * scale, color="white", markeredgecolor=BLUE, markeredgewidth=3.5 * scale, zorder=4, animated=True)
    mini.set_xticks([])
    mini.set_yticks([])
    for side in mini.spines.values():
        side.set_visible(False)
    # The frame and label tab, under the minimap axes (which draw after it).
    figure.add_artist(Rectangle((MINI[0], MINI[1]), MINI[2] - MINI[0], MINI[3] - MINI[1], transform=figure.transFigure, facecolor=PAGE, linewidth=0, zorder=6))
    figure.text((MINI[0] + MINI[2]) / 2, MINI[1] + 0.0225, "WHOLE ROUTE", color=INK, fontproperties=black, fontsize=19 * scale, ha="center", va="center", zorder=9)
    mini.set_zorder(8)

    # ---- the card
    shadow = FancyBboxPatch((card_at[0] + 0.004, card_at[1] - 0.007), card_at[2] - card_at[0], card_at[3] - card_at[1], boxstyle="round,pad=0,rounding_size=0.012",
                            transform=figure.transFigure, facecolor="black", alpha=0.28, linewidth=0, zorder=6)
    plate = FancyBboxPatch((card_at[0], card_at[1]), card_at[2] - card_at[0], card_at[3] - card_at[1], boxstyle="round,pad=0,rounding_size=0.012",
                           transform=figure.transFigure, facecolor=PAGE, linewidth=0, zorder=7)
    figure.add_artist(shadow)
    figure.add_artist(plate)
    heading = figure.text(CARD[0] + 0.022, CARD[3] - 0.020, title, color=INK, fontproperties=impact, fontsize=64 * scale, va="top", zorder=10)
    room_to = CARD[2] - 0.024
    if subtitle:
        tag = figure.text(CARD[2] - 0.024, CARD[3] - 0.034, subtitle, color=GREY, fontproperties=black, fontsize=22 * scale, ha="right", va="top", zorder=10)
        room_to = _extent(figure, tag)[0] - TITLE_GAP
    # A long place name is set smaller until it ends before the day beside it ("STEAMBOAT SPRINGS" ran under "DAY TEN").
    left, right = _extent(figure, heading)
    heading.set_fontsize(fitted_size(right - left, room_to - left, 64 * scale))
    figure.add_artist(plt.Line2D([CARD[0] + 0.024, CARD[2] - 0.024], [0.862, 0.862], transform=figure.transFigure, color=INK, linewidth=2.2 * scale, zorder=10))
    columns = [CARD[0] + 0.024 + index * 0.118 for index in range(3)]
    labels = ["MILES", "RIDING", "FEET CLIMBED"]
    for x, label in zip(columns, labels):
        figure.text(x, 0.757, label, color=ORANGE, fontproperties=black, fontsize=17 * scale, va="baseline", zorder=10)
    values = [figure.text(x, 0.790, "", color=INK, fontproperties=impact, fontsize=47 * scale, va="baseline", animated=True, zorder=10) for x in columns]
    subs = [figure.text(x, 0.724, "", color=GREY, fontproperties=georgia, fontsize=17 * scale, va="baseline", animated=True, zorder=10) for x in columns]
    trip_value = trip_sub = None
    if trip_before_mi is not None:
        # The trip's row: a second rule, the label in the first column, the miles and the kilometres counting up beside it.
        figure.add_artist(plt.Line2D([CARD[0] + 0.024, CARD[2] - 0.024], [0.700, 0.700], transform=figure.transFigure, color=INK, linewidth=2.2 * scale, zorder=10))
        figure.text(columns[0], 0.662, TRIP_LABEL, color=ORANGE, fontproperties=black, fontsize=17 * scale, va="baseline", zorder=10)
        trip_value = figure.text(columns[1], 0.659, "", color=INK, fontproperties=impact, fontsize=34 * scale, va="baseline", animated=True, zorder=10)
        trip_sub = figure.text(CARD[2] - 0.024, 0.662, "", color=GREY, fontproperties=georgia, fontsize=17 * scale, ha="right", va="baseline", animated=True, zorder=10)

    # ---- the elevation of the day along the bottom
    step = max(1, len(km) // 2400)
    floor = float(ele.min()) - 60.0
    profile.fill_between(km[::step], ele[::step], floor, color=SAND, linewidth=0)
    profile.set_xlim(0, total_km)
    profile.set_ylim(floor, float(ele.max()) + 80.0)
    for side in ("top", "right", "left"):
        profile.spines[side].set_visible(False)
    profile.spines["bottom"].set_color(INK)
    marks = list(range(0, int(total_km / KM_PER_MILE) + 1, 25))
    profile.set_xticks([m * KM_PER_MILE for m in marks])
    profile.set_xticklabels([f"{m} mi" for m in marks], color=INK, fontproperties=black, fontsize=11 * scale)
    profile.set_yticks([])
    profile.tick_params(axis="x", length=0, pad=10 * scale)
    figure.text(0.045, 0.178, "ELEVATION", color=INK, fontproperties=black, fontsize=12 * scale, va="bottom", zorder=9)
    profile.plot(km[::step], ele[::step], color=INK, linewidth=2.2 * scale)
    done_fill = profile.fill_between([0, 0], [floor, floor], floor, color=ORANGE, linewidth=0, animated=True)
    (cursor,) = profile.plot([], [], color=INK, linewidth=3.0 * scale, animated=True)
    (cursor_dot,) = profile.plot([], [], marker="o", markersize=12 * scale, color="white", markeredgecolor=ORANGE, markeredgewidth=3.5 * scale, animated=True, clip_on=False)

    figure.canvas.draw()
    background = figure.canvas.copy_from_bbox(figure.bbox)
    state: dict[str, Any] = {"fill": done_fill, "place": None, "pop": 0, "shown": None}
    end_s = at_km(track, end_km)["t"]
    hold_km = end_km - hold_place_mi * KM_PER_MILE
    hold_s = at_km(track, max(0.0, hold_km))["t"]

    def draw(share: float) -> None:
        if field is None:
            now_km = end_km * share
        else:  # by the clock: the rider's own dot waits where the rider waited, and the field keeps moving
            now_km = min(end_km, float(np.interp(end_s * share, seconds_at, km)))
        head = at_km(track, now_km)
        if field is not None:
            now_s = end_s * share
            their_lat, their_lon = field.where(now_s)
            others.set_data(their_lon, their_lat)
            shown = now_km >= place_from_mi * KM_PER_MILE
            judged_s = min(now_s, hold_s)
            place = field.place(judged_s, min(now_km, hold_km)) if shown else None
            state["pop"] = POP_FRAMES if None not in (state["place"], place) and state["place"] != place else max(0, state["pop"] - 1)
            state["place"] = place
            number, tail = ordinal(place) if shown else ("", "")
            size_pt = PLACE_PT * scale * (1.0 + 0.16 * state["pop"] / POP_FRAMES)
            place_number.set_text(number)
            place_number.set_fontsize(size_pt)
            edge = place_number.get_window_extent(figure.canvas.get_renderer())
            place_tail.set_text(tail)
            place_tail.set_fontsize(size_pt * 0.42)
            place_tail.set_position(((edge.x1 + 8 * scale) / width, place_y + 0.54 * size_pt * (dpi / 72.0) / height))
            place_of.set_text(f"OF {field.starters} RIDERS" if shown else "")
        mask = km <= now_km
        done_line.set_data(np.append(lon[mask], head["lon"]), np.append(lat[mask], head["lat"]))
        dot.set_data([head["lon"]], [head["lat"]])
        mini_done.set_data(np.append(lon[mask], head["lon"]), np.append(lat[mask], head["lat"]))
        mini_dot.set_data([head["lon"]], [head["lat"]])
        shown_now = figures_at(track, now_km, gained, rode)
        state["shown"] = shown_now
        values[0].set_text(f"{shown_now['miles']:.1f}")
        values[1].set_text(shown_now["riding"])
        values[2].set_text(f"{shown_now['climb_ft']:,}")
        subs[0].set_text(f"{shown_now['km']:.1f} km")
        subs[1].set_text("")
        subs[2].set_text(f"{shown_now['climb_m']:,} m")
        if trip_value is not None:
            trip_value.set_text(f"{trip_before_mi + shown_now['miles']:,.1f} MILES")
            trip_sub.set_text(f"{(trip_before_mi + shown_now['miles']) * KM_PER_MILE:,.1f} km")
        figure.canvas.restore_region(background)
        state["fill"].remove()
        state["fill"] = profile.fill_between(np.append(km[mask][::step], now_km), np.append(ele[mask][::step], head["ele"]), floor, color=ORANGE, linewidth=0, animated=True)
        cursor.set_data([now_km, now_km], [floor, head["ele"]])
        cursor_dot.set_data([now_km], [head["ele"]])
        for artist in (done_line, others, dot) if field is not None else (done_line, dot):
            main.draw_artist(artist)
        for artist in (mini_done, mini_dot):
            mini.draw_artist(artist)
        for artist in (*values, *subs, *((trip_value, trip_sub) if trip_value is not None else ()), *((place_number, place_tail, place_of) if field is not None else ())):
            figure.draw_artist(artist)
        for artist in (state["fill"], cursor, cursor_dot):
            profile.draw_artist(artist)

    # The card is a whole number of frames: the report gives that, so a label row asks for what the file holds
    # (20.5 s is 614 frames, 20.487 s; a row with end 20.5 would ask for 615).
    # ``hold_after_s``: the finished card stays on that much longer, the drawing at the pace of ``seconds`` (his takes over
    # TD-9's card run 31 s: slowing the drawing to fill them would undo the pace he set by hand).
    drawn_frames = max(2, round(seconds * 30000 / 1001))
    frame_count = max(2, round((seconds + max(0.0, hold_after_s)) * 30000 / 1001))
    length = frame_count * 1001 / 30000

    def fill_report(path: Path) -> None:
        final = figures_at(track, end_km, gained, rode)
        place_end = field.place(min(end_s, hold_s), min(end_km, hold_km)) if field is not None else None
        report.update({
            "path": str(path), "title": title, "subtitle": subtitle, "count_stops": {"km": round(end_km, 1), "why": why}, "figures": final,
            "card_reads": {"miles": f"{final['miles']:.1f}", "riding": final["riding"], "feet_climbed": f"{final['climb_ft']:,}",
                           "km": f"{final['km']:.1f} km", "m": f"{final['climb_m']:,} m"},
            "place": ("".join(ordinal(place_end)), f"OF {field.starters} RIDERS") if field is not None else None,
            # What the count under the place is a count of (`place_of_starters`): the riders that started with him.
            "field": {"started": field.starters, "reported": field.reported + 1, "reads": field.starters} if field is not None else None,
            "trip": {"before_mi": trip_before_mi, "total_mi": round(trip_before_mi + final["miles"], 1),
                     "card_reads": [TRIP_LABEL, f"{trip_before_mi + final['miles']:,.1f} MILES", f"{(trip_before_mi + final['miles']) * KM_PER_MILE:,.1f} km"]}
            if trip_before_mi is not None else None,
            "map": tile_summary(map_report) if not plain else "plain", "borders": borders_from, "towns": len(features.get("places", [])),
            "window": [round(value, 4) for value in box], "frames": frame_count, "seconds": round(length, 3),
            "label_end": math.floor(length * 1000) / 1000,
        })

    if still is not None:
        draw(still)
        from PIL import Image

        picture_path = Path(still_path or target.with_suffix(".png"))
        picture_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.asarray(figure.canvas.buffer_rgba())).convert("RGB").save(str(picture_path))
        plt.close(figure)
        fill_report(picture_path)
        report["still"] = {"share": still, **(state["shown"] or {}), "place": state["place"]}
        return picture_path

    from route_animation.audio_bed import decode, lufs
    from route_animation.audio_bed import bed, talk_beside

    target = target if force else next_free(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        warned: list[str] = []
        avoid = (talk_beside(bed_source, warned) if bed_avoid is None else list(bed_avoid)) if bed_source else []
        wave = bed(length, Path(folder) / "bed.wav", source=bed_source, fade_out_s=min(SOUND_FADE_S, length / 2), avoid=avoid, warn=warned)
        report["sound"] = {"from": str(bed_source) if bed_source else "the committed riding loop", "lufs": lufs(decode(wave)[: int(length * 48000)]),
                           "talk_avoided": len(avoid)}
        for line in warned:
            report.setdefault("warnings", []).append(line)
            sys.stderr.write(f"warning: {line}\n")
        command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-r", FPS, "-i", "-", "-i", str(wave),
                   "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest",
                   "-vf", f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{REC709}", "-c:v", "libx264", "-preset", "medium", "-crf", "14",
                   "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-r", FPS, str(target)]
        encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
        for number in range(frame_count):
            draw(_ease((min(1.0, number / (drawn_frames - 1)) - LEAD_SHARE) / DRAW_SHARE))
            encoder.stdin.write(np.asarray(figure.canvas.buffer_rgba()).tobytes())
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise RuntimeError(f"ffmpeg could not write {target}")
    plt.close(figure)
    fill_report(target)
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.end_card", description="The end-of-day card, or with --to-km a mid-day resupply card. "
                                     "Touches the network only for map tiles that are not on disk (never with --offline).")
    parser.add_argument("--day", type=int, default=None, help='the day of the tour: the title is "DAY TWO" (words to twenty, then "DAY 21")')
    parser.add_argument("--title", default=None, help="the title, when it is not the day")
    parser.add_argument("--track", default=None, help="track.json from `route_card track`")
    parser.add_argument("--ride", default=None, help="the ride file, when there is no track.json yet")
    parser.add_argument("--features", default=None, help="map_features.json (towns, borders); default: the one beside the track, when there is one")
    parser.add_argument("--tiles", default=None, help=f"the map tile folder; default: {tile_folder()}")
    parser.add_argument("--days", default=str(DAYS), help="the whole route by day, for the minimap")
    parser.add_argument("--base-picture", default=str(BASE_PICTURE), help="the whole-route map picture behind the minimap")
    parser.add_argument("--base-box", default=str(BASE_BOX))
    parser.add_argument("--out", required=True, help="the mp4 to write. Never written over: if it exists the next free letter is used and printed")
    parser.add_argument("--force", action="store_true", help="write over --out (never for a file that is in a media pool)")
    parser.add_argument("--seconds", type=float, default=SECONDS)
    parser.add_argument("--hold-after", type=float, default=0.0, help="seconds the finished card stays on after the drawing, on top of --seconds (the drawing "
                        "keeps its pace): for a take that runs longer than the card")
    parser.add_argument("--end-km", type=float, default=None, help="where the count stops; default: where the riding stops (the last tenth of a km before a "
                        "final stand of 5 minutes or more with under 1 km after it)")
    parser.add_argument("--to-km", type=float, default=None, help="a mid-day card: the count and the drawing stop at this distance (a resupply point)")
    parser.add_argument("--bed", default=None, help="riding sound from the day (a wav or media file), laid under the whole card at the riding-sound level; "
                        "default: the committed loop of riding sound")
    parser.add_argument("--bed-avoid", action="append", default=None, help="a shots.json or words file of the --bed source: its talk shots and words are "
                        "kept out of the bed (repeat for both). Default: shots.json and words_built.json beside the --bed file (W/<key>/)")
    parser.add_argument("--still", type=float, default=None, help="write one frame at this share of the drawing (0 to 1)")
    parser.add_argument("--png", default=None)
    parser.add_argument("--hold-place-mi", type=float, default=PLACE_HOLD_MI, help="the place stops changing this many miles before the day's end (0: it changes to the end)")
    parser.add_argument("--place-from-mi", type=float, default=PLACE_FROM_MI, help="no place is shown before this many miles")
    parser.add_argument("--field", default=None, help="field.json from `python -m route_animation.riders build`: the other riders as dots, and the place held")
    parser.add_argument("--offline", action="store_true", help="never fetch a map tile: use the best zoom that is whole on disk")
    parser.add_argument("--plain", action="store_true", help="allow a card with no map picture (for a look; not for a timeline)")
    parser.add_argument("--trip-before", type=float, default=None, help="the trip's miles ridden before this day, by hand; default on an end-of-day card: the sum of "
                        "the earlier days in days_table.json (beside --days)")
    parser.add_argument("--no-trip-total", action="store_true", help="leave the trip total off the card (the cards up to Day Six were made without it)")
    args = parser.parse_args(argv)
    if args.title is None and args.day is None:
        parser.error("give --day N (or --title)")
    if not (args.track or args.ride):
        parser.error("give --track (track.json) or --ride (the ride file)")
    if args.track:
        track = json.loads(Path(args.track).read_text(encoding="utf-8"))
        track = track if isinstance(track, list) else track.get("track") or track.get("rows")
    else:
        track = load_track(args.ride)
    features_path = Path(args.features) if args.features else (Path(args.track).with_name("map_features.json") if args.track else None)
    features: dict[str, Any] = {}
    if features_path is not None and features_path.exists():
        features = json.loads(features_path.read_text(encoding="utf-8"))
    elif features_path is None:
        # A ride file has no folder of its own: the towns and borders are kept beside the day's track.json.
        sys.stderr.write("--ride reads no map features: no town is named and the borders are the committed coarse lines. "
                         "Give --track W/route/track.json instead (its map_features.json is read from beside it), or --features <file>\n")
    else:
        sys.stderr.write(f"no {features_path}: no town is named and the borders are the committed coarse lines. "
                         f"Run `python -m route_animation.route_card places {Path(args.track) if args.track else '<track.json>'} --km 0` once with the network, "
                         "which writes it there\n")
    field = load_field(args.field) if args.field else None
    report: dict[str, Any] = {}
    if args.title:
        # A resupply point the map has no town for (Sargents, Day Twelve) is named by hand, and is still not the day's end.
        title, subtitle = args.title, day_title(args.day) if args.to_km is not None else ""
    elif args.to_km is not None:
        # A resupply card is named for its town (or RESUPPLY), with the day smaller: it is not the end of the day.
        title, subtitle = stop_title(place_near(features, at_km(track, arrival(track, args.to_km)["km"]))), day_title(args.day)
    else:
        title, subtitle = day_title(args.day), ""
    # The trip total is on every end-of-day card unless it is told off (his note of 2026-12-09). Not on a mid-day card, nor on a
    # card with a title of its own, nor on the first day's, where it is the day's own figure.
    trip_before = None
    table: list[dict[str, Any]] = []
    if args.trip_before is not None:
        trip_before = args.trip_before
    elif not args.no_trip_total and args.day is not None and args.day > 1 and args.to_km is None and not args.title:
        from route_animation.route_data import load_days, trip_miles_before

        try:
            table = load_days(Path(args.days).parent)[1]
            trip_before = trip_miles_before(args.day, table)
        except ValueError as problem:
            parser.error(f"{problem}, or --no-trip-total")
    render_end_card(track, features, args.out, title=title, subtitle=subtitle, trip_before_mi=trip_before, tiles=args.tiles, days=args.days, base_picture=args.base_picture,
                    base_box=args.base_box, seconds=args.seconds, hold_after_s=args.hold_after, still=args.still, still_path=args.png, bed_source=args.bed,
                    bed_avoid=None if args.bed_avoid is None else talk_spans(*args.bed_avoid), field=field,
                    hold_place_mi=args.hold_place_mi, place_from_mi=args.place_from_mi, end_km=args.end_km, to_km=args.to_km, network=not args.offline,
                    plain=args.plain, force=args.force, report=report)
    json.dump(report, sys.stdout, indent=1)
    sys.stdout.write("\n")
    if args.still is None and report.get("path"):
        # The card's record beside the clip, as the day map and the detour map keep theirs: the judge reads what the
        # card says from it (`place_of_starters`).
        Path(report["path"]).with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    stale = table_disagrees(table, args.day, report)
    if stale:
        sys.stderr.write(stale + "\n")
        return 1
    return 0


def table_disagrees(table: Sequence[dict[str, Any]], day: int | None, report: dict[str, Any]) -> str:
    """What is wrong when the days table has other miles for this day than the card just counted, else "".

    The card's trip total is the earlier days of the table plus the miles it counts itself; the next day's opening
    map sums the table alone. TD-10: the table (built before the count's end moved) had 138.9 miles where the card
    counted 139.0, so the card read 1,636.1 and Day 11's map 1,636.0.
    """
    counted = (report.get("figures") or {}).get("miles")
    row = next((one for one in table if [int(n) for n in one.get("covers", [one["day"]])] == [day]), None)
    if row is None or counted is None or abs(float(row["miles"]) - float(counted)) < 0.05:
        return ""
    return (f"days_table.json has day {day} at {float(row['miles']):.1f} miles and this card counts {float(counted):.1f}: the next day's opening map would "
            "not read this card's trip total. Build the table again (python -m route_animation.route_data build --rides <the ride files> --no-picture) "
            "and make the cards of the days after it again")


if __name__ == "__main__":
    raise SystemExit(main())
