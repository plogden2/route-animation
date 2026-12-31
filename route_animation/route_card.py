"""The ride file: the day's track, its figures, what the map names along it, and the map picture behind a route.

Everything a route animation, a narration note or a title needs from the ride file starts here. The animations
themselves are `end_card` (the end-of-day card, and a mid-day resupply card with `--to-km`) and `day_map` (the opening
map of a later day).

```bash
python -m route_animation.route_card track "E:/TD Ride Files/td_day_2.fit" --out tmp/TD-2/route/track.json   # no network
python -m route_animation.route_card facts  tmp/TD-2/route/track.json --km 174 188.8                         # no network
python -m route_animation.route_card places tmp/TD-2/route/track.json --km 0 12 20     # named trail, road, water at a distance
python -m route_animation.route_card stops  tmp/TD-2/route/track.json                  # where the rider stood, and what is there
```

Which commands touch the network: `track` and `facts` never do. `places` and `stops` ask OpenStreetMap (Overpass)
for a padded box around the whole day, once, and keep the answer in `map_features.json` beside the track; each answer
by distance is also kept in `places.json` there, so a second call for the same distance needs no network. With
`--offline` they never ask. The request is a bounding box, not the track.

The map behind a route is OpenTopoMap tiles, kept in one folder for every day (`data/tiles`, or `ROUTE_ANIMATION_TILES`),
never fetched twice. Without the network the best zoom that is whole on disk is used and the missing tiles are named.

A place said in a voice-over line is checked here first: ``places`` prints what the map names at that distance. A
name that is not on that list is a guess.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Sequence

FPS = "30000/1001"
SIZE = (3840, 2160)
OVERPASS_SERVERS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
TILE_SERVERS = ("https://a.tile.opentopomap.org", "https://b.tile.opentopomap.org", "https://c.tile.opentopomap.org")
TILE_CREDIT = "Map: OpenTopoMap (CC-BY-SA), data \u00a9 OpenStreetMap contributors, SRTM"
MAX_TILES = 160
MAX_ZOOM = 15
KM_PER_MILE = 1.609344
FEET_PER_M = 3.28084

# Where saved data lives. `data/` is local, too big for git and not scratch (see data/README.md); `assets/` is committed.
REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data"
ASSETS = Path(__file__).resolve().parent / "assets"
ROUTE_ASSETS = ASSETS / "route"
TILES = DATA / "tiles"
# Read after the tile folder, never written: where tiles were kept before `data/tiles`.
TILE_FALLBACKS: tuple[Path, ...] = ()

# The whole Tour Divide runs on Mountain Daylight Time in June. A ride file's own offset wins when it has one.
LOCAL_UTC_OFFSET_H = -6.0
LOCAL_ZONE = "MDT"
# The day's count stops at the last point before a stand this long that is followed by less than this much riding.
FINAL_STAND_S = 300.0
FINAL_STAND_KM = 1.0
MOVING_KMH = 2.0


def tile_folder() -> Path:
    """The folder map tiles are kept in: `ROUTE_ANIMATION_TILES` when it is set, else `data/tiles`."""
    return Path(os.environ.get("ROUTE_ANIMATION_TILES") or TILES)


# --------------------------------------------------------------------------
# The ride


def fill_altitude(values: Sequence[float | None]) -> list[float]:
    """Heights with the missing ones filled from their neighbours.

    A ride file row with no height, or a height of exactly 0 m, is missing: counted as real it adds the whole jump from
    sea level as climbing (917 m on Day Three). Missing rows take a straight line between the real heights either
    side; at an end of the file they take the nearest real height.
    """
    import numpy as np

    raw = np.array([float("nan") if value is None or float(value) == 0.0 else float(value) for value in values], dtype=float)
    good = ~np.isnan(raw)
    if not good.any():
        return [0.0] * len(raw)
    index = np.arange(len(raw))
    return [round(float(value), 1) for value in np.interp(index, index[good], raw[good])]


def read_ride(path: Path | str) -> tuple[list[dict[str, float]], float | None]:
    """A ride file read once: its track, and the hours from UTC to the rider's clock when the file says.

    A track row is seconds from the start, latitude, longitude, elevation in meters, distance in km, and `unix`, the
    clock time of the row (absent when the file has no times). A FIT row also has `speed`, the unit's own speed in m/s,
    when the record carries it. The offset comes from a FIT file's activity record.
    """
    path = Path(path)
    rows: list[dict[str, float]] = []
    heights: list[float | None] = []
    offset: float | None = None
    if path.suffix.lower() == ".fit":
        import fitparse

        start = None
        for message in fitparse.FitFile(str(path)).get_messages():
            if message.name == "activity":
                values = message.get_values()
                if values.get("local_timestamp") is not None and values.get("timestamp") is not None:
                    offset = round((values["local_timestamp"] - values["timestamp"]).total_seconds() / 900.0) / 4.0
                continue
            if message.name != "record":
                continue
            values = message.get_values()
            if values.get("position_lat") is None or values.get("distance") is None:
                continue
            start = start or values["timestamp"]
            heights.append(values.get("enhanced_altitude") if values.get("enhanced_altitude") is not None else values.get("altitude"))
            row = {
                "t": (values["timestamp"] - start).total_seconds(),
                "lat": values["position_lat"] * 180 / 2**31,
                "lon": values["position_long"] * 180 / 2**31,
                "ele": 0.0,
                "km": float(values["distance"]) / 1000.0,
                "unix": values["timestamp"].replace(tzinfo=datetime.timezone.utc).timestamp(),
            }
            # The unit's own speed, m/s, when the record has it (the speedometer reads it before distance over time).
            device = values.get("enhanced_speed") if values.get("enhanced_speed") is not None else values.get("speed")
            if device is not None:
                row["speed"] = float(device)
            rows.append(row)
    elif path.suffix.lower() == ".gpx":
        import xml.etree.ElementTree as ET

        start = None
        km = 0.0
        previous = None
        for point in ET.parse(str(path)).getroot().iter():
            if not point.tag.endswith("trkpt"):
                continue
            lat, lon = float(point.get("lat")), float(point.get("lon"))
            ele = stamp = None
            for child in point:
                if child.tag.endswith("ele") and child.text:
                    ele = float(child.text)
                if child.tag.endswith("time") and child.text:
                    stamp = datetime.datetime.fromisoformat(child.text.strip().replace("Z", "+00:00"))
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
            if previous is not None:
                km += _meters(previous, (lat, lon)) / 1000.0
            previous = (lat, lon)
            start = start or stamp
            heights.append(ele)
            row = {"t": (stamp - start).total_seconds() if stamp and start else float(len(rows)), "lat": lat, "lon": lon, "ele": 0.0, "km": km}
            if stamp is not None:
                row["unix"] = stamp.timestamp()
            rows.append(row)
        if any("unix" not in row for row in rows):  # times on some points only: no clock at all, so every row has the same keys
            for row in rows:
                row.pop("unix", None)
    else:
        raise ValueError(f"{path}: a ride file is .fit or .gpx")
    if not rows:
        raise ValueError(f"{path}: no positions in the file")
    for row, height in zip(rows, fill_altitude(heights)):
        row["ele"] = height
    return rows, offset


def load_track(path: Path | str) -> list[dict[str, float]]:
    """The track of a ride file (see `read_ride`)."""
    return read_ride(path)[0]


def ride_utc_offset(path: Path | str) -> float | None:
    """Hours from UTC to the rider's clock, when the ride file says. None otherwise."""
    return read_ride(path)[1]


def cut_track(track: list[dict[str, float]], *, from_km: float | None = None, to_km: float | None = None) -> list[dict[str, float]]:
    """A stretch of a track as a track of its own: seconds and km start at 0, the clock stays.

    For a ride file that holds two days (`td_day_13.fit` is 39 hours): each day's card needs its own stretch.
    """
    low = track[0]["km"] if from_km is None else from_km
    high = track[-1]["km"] if to_km is None else to_km
    rows = [row for row in track if low <= row["km"] <= high]
    if len(rows) < 2:
        raise ValueError(f"no track between km {low:.1f} and {high:.1f}")
    first = rows[0]
    return [{**row, "t": row["t"] - first["t"], "km": row["km"] - first["km"]} for row in rows]


def _meters(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 111200.0, (a[1] - b[1]) * 111200.0 * math.cos(math.radians(a[0])))


def _to_line_m(spot: tuple[float, float], line: list[list[float]]) -> float:
    """Meters from ``spot`` to the nearest point of a polyline."""
    squeeze = math.cos(math.radians(spot[0]))
    best = float("inf")
    px, py = 0.0, 0.0
    points = [((lon - spot[1]) * 111200.0 * squeeze, (lat - spot[0]) * 111200.0) for lat, lon in line]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        share = 0.0 if span <= 0 else min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / span))
        best = min(best, math.hypot(ax + share * dx - px, ay + share * dy - py))
    if len(points) == 1:
        best = math.hypot(points[0][0], points[0][1])
    return best


def at_km(track: list[dict[str, float]], km: float) -> dict[str, float]:
    """The track row at a distance, interpolated. At a place the rider stood, the row of arriving there."""
    import bisect

    kms = [row["km"] for row in track]
    index = min(max(1, bisect.bisect_left(kms, km)), len(track) - 1)
    left, right = track[index - 1], track[index]
    span = right["km"] - left["km"]
    share = 0.0 if span <= 0 else min(1.0, max(0.0, (km - left["km"]) / span))
    return {key: left[key] + (right[key] - left[key]) * share for key in left if key in right}


def backtracks(track: list[dict[str, float]], *, within_m: float = 8.0, rode_m: float = 40.0, back: int = 400) -> list[dict[str, float]]:
    """Places the rider came back to within a few minutes: a missed turn shows as one of these. The whole day.

    A row counts when one of the ``back`` rows before it is within ``within_m`` of it, at least 12 s and ``rode_m`` of
    riding earlier; the earliest such row is the one reported. Finds a minute apart are one find.
    """
    import numpy as np

    count = len(track)
    if count < 2:
        return []
    t = np.array([row["t"] for row in track])
    km = np.array([row["km"] for row in track])
    lat = np.array([row["lat"] for row in track])
    lon = np.array([row["lon"] for row in track])
    squeeze = np.cos(np.radians(lat))
    earliest = np.full(count, -1, dtype=np.int64)
    for step in range(1, min(back, count - 1) + 1):  # nearer rows first, so a farther match overwrites: the earliest wins
        here, there = slice(step, count), slice(0, count - step)
        apart = np.hypot((lat[here] - lat[there]) * 111200.0, (lon[here] - lon[there]) * 111200.0 * squeeze[here])
        hit = (t[here] - t[there] >= 12) & ((km[here] - km[there]) * 1000 >= rode_m) & (apart < within_m)
        earliest[step:][hit] = np.nonzero(hit)[0]
    found: list[dict[str, float]] = []
    for index in np.nonzero(earliest >= 0)[0]:
        other = int(earliest[index])
        if not found or t[index] - found[-1]["t"] > 60:
            found.append({"t": float(t[index]), "km": round(float(km[index]), 2), "left_at_t": float(t[other]), "extra_m": round(float(km[index] - km[other]) * 1000)})
    return found


def _stands(track: list[dict[str, float]], least_s: float, within_km: float = 0.05) -> list[tuple[int, int]]:
    """(first row, last row) of every stretch of at least ``least_s`` seconds without moving ``within_km``."""
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(track):
        last = index
        while last + 1 < len(track) and track[last + 1]["km"] - track[index]["km"] < within_km:
            last += 1
        if track[last]["t"] - track[index]["t"] >= least_s:
            found.append((index, last))
            index = last + 1
        else:
            index += 1
    return found


def stops(track: list[dict[str, float]], *, least_s: float = 120.0, within_km: float = 0.05) -> list[dict[str, float]]:
    """Where the rider stood still: at least ``least_s`` seconds without moving ``within_km``.

    A resupply stop is one of these. A long, slow climb on foot also shows up
    as a run of short stops a few hundred meters apart; the footage says which.
    """
    return [
        {"km": round(track[first]["km"], 1), "minutes": round(track[first]["t"] / 60.0, 1), "stopped_s": round(track[last]["t"] - track[first]["t"])}
        for first, last in _stands(track, least_s, within_km)
    ]


def climb_m(ele, window: int = 15):
    """Running total of the metres climbed, from a lightly smoothed profile (a ride file's height is noisy).

    The one climbing formula: the end card, the title, the description and the thumbnail all read it.
    """
    import numpy as np

    ele = np.asarray(ele, dtype=float)
    padded = np.pad(ele, (window // 2, window - 1 - window // 2), mode="edge")
    smooth = np.convolve(padded, np.ones(window) / window, mode="valid")
    return np.cumsum(np.clip(np.diff(smooth, prepend=smooth[0]), 0.0, None))


def count_end(track: list[dict[str, float]], *, stand_s: float = FINAL_STAND_S, within_km: float = FINAL_STAND_KM) -> dict[str, Any]:
    """Where the day's count stops: when the riding stops, at the last whole tenth of a kilometre.

    The riding stops at the first stand of ``stand_s`` or more that has less than ``within_km`` of movement after it
    (rolling from the motel door to the shop is not riding). With no such stand the day ends at the file's last tenth
    of a kilometre (Day One: the sign in Fernie).
    """
    total = track[-1]["km"]
    for first, last in _stands(track, stand_s):
        # A stand is found from the first row within 50 m of it, which is still rolling in. Where he stood is where
        # the middle of the time was spent.
        middle = (track[first]["t"] + track[last]["t"]) / 2
        at = track[next(index for index in range(first, last + 1) if track[index]["t"] >= middle)]["km"]
        if total - at < within_km:
            stood = round(track[last]["t"] - track[first]["t"])
            return {"km": math.floor(at * 10 + 1e-6) / 10, "why": f"stood {stood} s at km {at:.2f}, then moved {total - at:.2f} km", "stood_s": stood}
    return {"km": math.floor(total * 10 + 1e-6) / 10, "why": "the last whole tenth of a kilometre of the file", "stood_s": 0}


def moving_seconds(track: list[dict[str, float]], *, to_km: float | None = None, over_kmh: float = MOVING_KMH) -> float:
    """Seconds spent moving faster than ``over_kmh``, up to ``to_km``."""
    import numpy as np

    t = np.array([row["t"] for row in track])
    km = np.array([row["km"] for row in track])
    took, went = np.diff(t), np.diff(km)
    moving = (took > 0) & (went * 3600.0 > over_kmh * np.maximum(took, 1e-9))
    if to_km is not None:
        moving &= km[1:] <= to_km + 1e-9
    return float(took[moving].sum())


def _clock(unix: float | None, utc_offset_h: float, zone: str, *, date: bool = True) -> str | None:
    if unix is None:
        return None
    stamp = datetime.datetime.fromtimestamp(unix, datetime.timezone(datetime.timedelta(hours=utc_offset_h)))
    return stamp.strftime("%Y-%m-%d %H:%M" if date else "%H:%M") + (f" {zone}" if zone else "")


def _hours_minutes(seconds: float) -> str:
    hours, minutes = divmod(int(round(seconds / 60.0)), 60)
    return f"{hours}:{minutes:02d}"


def moving_curve(track: list[dict[str, float]], *, over_kmh: float = MOVING_KMH):
    """Seconds spent moving up to each row (``moving_seconds`` to that row's distance, for every row at once)."""
    import numpy as np

    t = np.array([row["t"] for row in track])
    km = np.array([row["km"] for row in track])
    took, went = np.diff(t), np.diff(km)
    moving = (took > 0) & (went * 3600.0 > over_kmh * np.maximum(took, 1e-9))
    return np.concatenate([[0.0], np.cumsum(np.where(moving, took, 0.0))])


def figures_at(track: list[dict[str, float]], km: float, gained=None, moving=None) -> dict[str, Any]:
    """The figures a card shows when the count has reached ``km``, rounded as the card prints them.

    ``riding`` is the moving time (``moving_seconds``), what the card shows as RIDING and the title's hours: the
    clock time from the start (``elapsed``) counted the stops (RIDING 20:03 on a day of 18:00 moving). ``moving`` is
    ``moving_curve(track)``, made once by a caller that asks for many distances.
    """
    import bisect

    import numpy as np

    head = at_km(track, km)
    if gained is None:
        gained = climb_m(np.array([row["ele"] for row in track]))
    if moving is None:
        moving = moving_curve(track)
    kms = [row["km"] for row in track]
    index = max(0, bisect.bisect_left(kms, km) - 1)
    climbed = float(gained[min(index, len(gained) - 1)])
    # The segments that end at or before ``km``, as `moving_seconds` counts them.
    rode = float(moving[max(0, bisect.bisect_right(kms, km + 1e-9) - 1)])
    return {
        "km": round(km, 1),
        "miles": round(km / KM_PER_MILE, 1),
        "elapsed_s": round(head["t"]),
        "elapsed": _hours_minutes(head["t"]),
        "riding_s": round(rode),
        "riding": _hours_minutes(rode),
        "climb_m": int(round(climbed)),
        "climb_ft": int(round(climbed * FEET_PER_M, -1)),
    }


def arrival(track: list[dict[str, float]], km: float, *, within_km: float = 0.3, stand_s: float = 120.0) -> dict[str, Any]:
    """Where and when the rider arrived at a stop at ``km`` (a resupply): the start of the first stand of ``stand_s``
    or more within ``within_km`` before it. The distance is cumulative and creeps on while he stands (GPS drift), so
    the first row at ``km`` itself came at the end of the stop: a resupply card counted to when he left the store.
    With no stand there, ``km`` itself."""
    for first, last in _stands(track, stand_s):
        if km - within_km <= track[first]["km"] <= km + 1e-6:
            # A stand is found from the first row within 50 m of it, which is still rolling in: he arrived where he
            # stopped moving.
            here = first
            while here < last and (track[here + 1]["km"] - track[here]["km"]) * 3600.0 > MOVING_KMH * max(track[here + 1]["t"] - track[here]["t"], 1e-9):
                here += 1
            return {"km": float(track[here]["km"]), "t": track[here]["t"],
                    "why": f"arrived at km {track[here]['km']:.2f} and stood {round(track[last]['t'] - track[here]['t'])} s"}
    return {"km": float(km), "t": at_km(track, km)["t"], "why": "no stop there: the distance asked for"}


def day_figures(track: list[dict[str, float]], *, end_km: float | None = None, utc_offset_h: float = LOCAL_UTC_OFFSET_H, zone: str = LOCAL_ZONE) -> dict[str, Any]:
    """The day's figures, once, for the title, the description, the end card and the thumbnail.

    The top figures (`km`, `miles`, `elapsed`, `moving`, `climb_m`, `climb_ft`) are at the point where the day's count
    stops (`count_stops`), not at the end of the file: the end card counts to exactly these. `file` holds what the
    ride file runs on to. `elapsed` is clock time from the first position; `moving` (also `riding`) leaves out
    everything slower than 2 km/h, and is the card's RIDING figure and the title's hours. Clock times need a track made by `load_track` (rows with `unix`).
    """
    import numpy as np

    ele = np.array([row["ele"] for row in track])
    gained = climb_m(ele)
    stop = count_end(track) if end_km is None else {"km": float(end_km), "why": "given", "stood_s": 0}
    shown = figures_at(track, stop["km"], gained)
    whole = figures_at(track, track[-1]["km"], gained)
    first, last, head = track[0], track[-1], at_km(track, stop["km"])
    return {
        **shown,
        # The card's RIDING figure and the title's hours: the moving time, the same number `figures_at` gives.
        "moving_s": shown["riding_s"],
        "moving": shown["riding"],
        "start": {"clock": _clock(first.get("unix"), utc_offset_h, zone), "unix": first.get("unix"), "lat": round(first["lat"], 5), "lon": round(first["lon"], 5),
                  "ele_m": round(first["ele"])},
        "end": {"clock": _clock(head.get("unix"), utc_offset_h, zone), "unix": head.get("unix"), "lat": round(head["lat"], 5), "lon": round(head["lon"], 5),
                "ele_m": round(head["ele"])},
        "count_stops": {"km": stop["km"], "why": stop["why"]},
        "lowest_m": round(float(ele.min())),
        "highest_m": round(float(ele.max())),
        "file": {"points": len(track), "km": round(last["km"], 2), "miles": round(last["km"] / KM_PER_MILE, 1), "elapsed": whole["elapsed"],
                 "moving": _hours_minutes(moving_seconds(track)), "climb_m": whole["climb_m"], "climb_ft": whole["climb_ft"],
                 "end_clock": _clock(last.get("unix"), utc_offset_h, zone)},
        "stops": stops(track),
        "backtracks": backtracks(track),
    }


def km_facts(track: list[dict[str, float]], km: float, *, utc_offset_h: float = LOCAL_UTC_OFFSET_H, zone: str = LOCAL_ZONE) -> dict[str, Any]:
    """What the ride file says about one distance: for a narration note or a caption, with no network.

    `minute` is minutes from the ride file's start to arriving at ``km``; `clock` the time of day then (None for a
    track with no times); `grade_pct` the average grade over the next kilometre; `stopped` whether a stand of two
    minutes or more starts within 50 m of there, and `stopped_s` how long it was.
    """
    total = track[-1]["km"]
    km = min(max(km, track[0]["km"]), total)
    here = at_km(track, km)
    far = min(total, km + 1.0)
    ahead = at_km(track, far)
    stand = next(((first, last) for first, last in _stands(track, 120.0) if abs(track[first]["km"] - km) <= 0.05), None)
    # Climbed since the start of the day, by the end card's own formula: an altitude beside a shot was read on TD-3 as
    # the day's climbing ("4,900 feet of climbing" at the top of a climb at 4,879 ft, about 3,000 ft into the day).
    import bisect

    climbed = climb_m([row["ele"] for row in track])
    index = min(len(track) - 1, bisect.bisect_left([row["km"] for row in track], km))
    return {
        "climbed_m": int(round(float(climbed[index]))),
        "climbed_ft": int(round(float(climbed[index]) * FEET_PER_M)),
        "km": round(km, 1),
        "miles": round(km / KM_PER_MILE, 1),
        "minute": round(here["t"] / 60.0),
        "elapsed": _hours_minutes(here["t"]),
        "clock": _clock(here.get("unix"), utc_offset_h, zone, date=False),
        "elevation_m": round(here["ele"]),
        "elevation_ft": round(here["ele"] * FEET_PER_M),
        "grade_pct": round((ahead["ele"] - here["ele"]) / ((far - km) * 10.0), 1) if far - km > 0.05 else 0.0,
        "stopped": stand is not None,
        "stopped_s": round(track[stand[1]]["t"] - track[stand[0]]["t"]) if stand else 0,
    }


# --------------------------------------------------------------------------
# The map


def _overpass(query: str) -> dict[str, Any] | None:
    """One Overpass query, tried on each server in turn with a growing wait. None when none of them answers."""
    import time

    body = urllib.parse.urlencode({"data": query}).encode()
    wait = 5.0
    for _attempt in range(3):
        for server in OVERPASS_SERVERS:
            request = urllib.request.Request(server, data=body, headers={"User-Agent": "route-card-script/1.0"})
            try:
                with urllib.request.urlopen(request, timeout=200) as answer:
                    return json.loads(answer.read().decode("utf-8"))
            except Exception as error:  # busy, or no network
                sys.stderr.write(f"{server}: {str(error)[:80]}\n")
        time.sleep(wait)
        wait *= 2
    return None


def _lines(element: dict[str, Any]) -> list[list[list[float]]]:
    lines = []
    if "geometry" in element:
        lines.append([[round(point["lat"], 5), round(point["lon"], 5)] for point in element["geometry"] if point])
    for member in element.get("members", []):
        if member.get("geometry") and member.get("role") != "inner":
            lines.append([[round(point["lat"], 5), round(point["lon"], 5)] for point in member["geometry"] if point])
    return [line for line in lines if len(line) >= 2]


def _day_box(track: list[dict[str, float]], pad_deg: float) -> list[float]:
    """South, west, north, east of the padded box around a day, to two decimals (what is sent to the map server)."""
    south = min(row["lat"] for row in track) - pad_deg
    north = max(row["lat"] for row in track) + pad_deg
    west = min(row["lon"] for row in track) - pad_deg * 1.6
    east = max(row["lon"] for row in track) + pad_deg * 1.6
    return [round(south, 2), round(west, 2), round(north, 2), round(east, 2)]


def map_features(track: list[dict[str, float]], cache: Path | str, *, pad_deg: float = 0.25, network: bool = True) -> dict[str, Any]:
    """Towns, lakes, rivers, and named trails and back roads for a padded box around the whole day. Fetched once.

    Three requests, each kept in the cache when it answers: what the map is drawn from, the named ways a place is
    checked against, and the borders. The cache remembers its box: a cache made for another day (a route folder copied
    to start the next day) is not used, it is fetched again, or with ``network=False`` it is an error.
    """
    cache = Path(cache)
    features: dict[str, Any] = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    south, west, north, east = _day_box(track, pad_deg)
    kept = features.get("box")
    if kept is not None and (kept[0] > south + 0.05 or kept[1] > west + 0.05 or kept[2] < north - 0.05 or kept[3] < east - 0.05):
        if not network:
            raise RuntimeError(f"{cache} was made for another day (its box is {kept}, this track needs {[south, west, north, east]})")
        sys.stderr.write(f"{cache} was made for another day; asking the map again\n")
        features = {}
    box = f"[out:json][timeout:170][bbox:{south:.2f},{west:.2f},{north:.2f},{east:.2f}];"
    changed = False
    if "places" not in features and network:
        raw = _overpass(
            box + '(node["place"~"^(city|town|village)$"]["name"];way["natural"="water"]["name"];'
            'relation["natural"="water"]["name"];way["waterway"="river"]["name"];);out tags geom qt;'
        )
        if raw is not None:
            features.update({"places": [], "water": [], "rivers": []})
            for element in raw.get("elements", []):
                tags = element.get("tags", {})
                if element["type"] == "node":
                    features["places"].append({"name": tags["name"], "kind": tags.get("place"), "lat": element["lat"], "lon": element["lon"]})
                    continue
                for line in _lines(element):
                    features["water" if tags.get("natural") == "water" else "rivers"].append({"name": tags.get("name", ""), "line": line})
            changed = True
    if "ways" not in features and network:
        raw = _overpass(
            box + '(way["highway"~"^(path|track|cycleway|footway|unclassified|tertiary|secondary)$"]["name"];'
            'way["waterway"="stream"]["name"];);out tags geom qt;'
        )
        if raw is not None:
            features.update({"ways": [], "streams": []})
            for element in raw.get("elements", []):
                tags = element.get("tags", {})
                for line in _lines(element):
                    if "waterway" in tags:
                        features["streams"].append({"name": tags.get("name", ""), "line": line})
                    else:
                        features["ways"].append({"name": tags.get("name", ""), "kind": tags.get("highway", ""), "line": line})
            changed = True
    if "borders" not in features and network:
        raw = _overpass(
            box + 'rel["boundary"="administrative"]["admin_level"~"^(2|4)$"];way(r)'
            f"({south:.2f},{west:.2f},{north:.2f},{east:.2f});out geom;"
        )
        if raw is not None:
            features["borders"] = [line for element in raw.get("elements", []) for line in _lines(element)]
            changed = True
    if changed:
        features["box"] = [south, west, north, east]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(features), encoding="utf-8")
    if "places" not in features:
        sys.stderr.write("no map features: nothing is named, and a card draws no towns\n")
    return {"places": [], "water": [], "rivers": [], "ways": [], "streams": [], "borders": [], **features}


def places_at(track: list[dict[str, float]], features: dict[str, Any], km: float) -> dict[str, Any]:
    """What the map names where the rider is at ``km``: the way under the wheels, water nearby, the nearest town."""
    here = at_km(track, km)
    spot = (here["lat"], here["lon"])
    squeeze = max(0.2, math.cos(math.radians(spot[0])))

    def nearest(rows: list[dict[str, Any]], limit_m: float) -> tuple[float, str] | None:
        best: tuple[float, str] | None = None
        reach_lat = limit_m / 111200.0
        reach_lon = reach_lat / squeeze
        for row in rows:
            line = row["line"]
            # A long road or river is near the rider when any of it is, not when its first point is.
            if not any(abs(lat - spot[0]) <= reach_lat + 0.02 and abs(lon - spot[1]) <= reach_lon + 0.03 for lat, lon in line):
                continue
            distance = _to_line_m(spot, line)
            if distance <= limit_m and (best is None or distance < best[0]):
                best = (distance, row["name"])
        return best

    way = nearest(features.get("ways", []), 35.0)
    water = nearest(features.get("water", []) + features.get("rivers", []) + features.get("streams", []), 400.0)
    town = min(
        ((_meters(spot, (place["lat"], place["lon"])) / 1000.0, place["name"]) for place in features.get("places", [])),
        default=None,
    )
    return {
        "km": round(km, 1),
        "miles": round(km / KM_PER_MILE, 1),
        "minutes": round(here["t"] / 60.0),
        "elevation_m": round(here["ele"]),
        "on": way[1] if way else "",
        "water": f"{water[1]} ({round(water[0])} m away)" if water else "",
        "nearest_town": f"{town[1]} ({town[0]:.0f} km away)" if town else "",
    }


def _track_mark(track: list[dict[str, float]]) -> str:
    """Enough of a track to know a cache beside it was made from it."""
    return f"{len(track)}:{track[-1]['km']:.3f}:{track[0]['lat']:.5f}:{track[0]['lon']:.5f}"


def places_cached(track: list[dict[str, float]], kms: Sequence[float], folder: Path | str, *, network: bool = True) -> list[dict[str, Any]]:
    """`places_at` for each distance, answered from `places.json` in ``folder`` when it was asked before.

    Only a distance not in the cache needs the map features, and only map features not on disk need the network.
    A row is kept only when both the towns and the named ways were on disk to make it: a row made while one of the
    two answers was missing (``"on": ""`` for want of the ways) is made again once it is there.
    """
    folder = Path(folder)
    cache = folder / "places.json"
    try:
        kept: dict[str, Any] = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    except ValueError:
        # a cache that cannot be read is no cache (TD-13: the command's own output was sent to places.json, which
        # emptied it before it was read, and every later call stopped on the empty file)
        kept = {}
    if not isinstance(kept, dict) or kept.get("track") != _track_mark(track):
        kept = {"track": _track_mark(track), "rows": {}}
    features = None
    answered: set[str] = set()
    rows = []
    changed = False
    for km in kms:
        key = f"{km:.1f}"
        if key not in kept["rows"]:
            if features is None:
                features = map_features(track, folder / "map_features.json", network=network)
                # map_features fills in empty lists for what was never answered: what is on disk says what was.
                on_disk = folder / "map_features.json"
                answered = set(json.loads(on_disk.read_text(encoding="utf-8"))) if on_disk.exists() else set()
            row = places_at(track, features, km)
            missing = [name for name in ("places", "ways") if name not in answered]
            if missing:
                rows.append({**row, "unnamed": f"no {' or '.join(missing)} in the map features on disk; run once with the network"})
                continue
            kept["rows"][key] = row
            changed = True
        rows.append(kept["rows"][key])
    if changed:
        folder.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
    return rows


# --------------------------------------------------------------------------
# The map picture


def _tile_x(lon: float, zoom: int) -> float:
    return (lon + 180.0) / 360.0 * 2**zoom


def _tile_y(lat: float, zoom: int) -> float:
    rad = math.radians(lat)
    return (1.0 - math.asinh(math.tan(rad)) / math.pi) / 2.0 * 2**zoom


def tiles_needed(west: float, east: float, south: float, north: float, pixels: int, max_tiles: int | None = None) -> tuple[int, list[tuple[int, int]]]:
    """The zoom that gives about ``pixels`` across a box with at most ``max_tiles`` tiles, and its tiles (x, y)."""
    limit = MAX_TILES if max_tiles is None else max_tiles
    zoom = MAX_ZOOM
    while zoom > 1:
        across = (_tile_x(east, zoom) - _tile_x(west, zoom)) * 256
        count = (int(_tile_x(east, zoom)) - int(_tile_x(west, zoom)) + 1) * (int(_tile_y(south, zoom)) - int(_tile_y(north, zoom)) + 1)
        if across <= pixels * 1.3 and count <= limit:
            break
        zoom -= 1
    return zoom, _tiles_of(west, east, south, north, zoom)


def _tiles_of(west: float, east: float, south: float, north: float, zoom: int) -> list[tuple[int, int]]:
    x0, x1 = int(_tile_x(west, zoom)), int(_tile_x(east, zoom))
    y0, y1 = int(_tile_y(north, zoom)), int(_tile_y(south, zoom))
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def is_picture(body: bytes) -> bool:
    """Whether a tile server's answer, or a tile on disk, is a PNG or a JPEG, by its first bytes."""
    return body[:8] == b"\x89PNG\r\n\x1a\n" or body[:3] == b"\xff\xd8\xff"


def basemap(west: float, east: float, south: float, north: float, pixels: int, cache: Path | str | None = None, *,
            also: Sequence[Path | str] = (), network: bool = True, max_tiles: int | None = None, report: dict[str, Any] | None = None) -> Any:
    """An OpenTopoMap picture of a box, as an array with rows spaced evenly in latitude. None when no zoom is whole.

    Tiles are fetched for the box only (the track is not sent), kept in ``cache`` (default: `tile_folder()`), and
    never fetched twice; ``also`` and `TILE_FALLBACKS` are read as well. The zoom is the one that gives about
    ``pixels`` across, capped so one picture is at most ``max_tiles`` tiles. When a tile of that zoom is neither on
    disk nor to be had (``network=False``, or the server did not answer), the next zoom down that is whole on disk is
    used: a softer map, never a missing one. ``report`` is filled with the zoom wanted, the zoom used and the tiles
    that were missing, and the same is written to stderr.
    """
    import io
    import time

    import numpy as np
    from PIL import Image

    cache = Path(cache) if cache is not None else tile_folder()
    folders = [cache, *(Path(folder) for folder in also), *TILE_FALLBACKS]

    def on_disk(zoom: int, x: int, y: int) -> Path | None:
        for folder in folders:
            path = folder / f"{zoom}_{x}_{y}.png"
            if path.exists() and path.stat().st_size > 0:
                with path.open("rb") as file:
                    if is_picture(file.read(8)):
                        return path
        return None

    wanted, _ = tiles_needed(west, east, south, north, pixels, max_tiles)
    missing_at_wanted: list[str] = []
    used = None
    for zoom in range(wanted, max(1, wanted - 4), -1):
        missing = [(x, y) for x, y in _tiles_of(west, east, south, north, zoom) if on_disk(zoom, x, y) is None]
        if missing and network and zoom == wanted:
            cache.mkdir(parents=True, exist_ok=True)
            for x, y in list(missing):
                # Each server in turn, from the one this tile is spread to. An answer that is not a picture (one
                # answered a tile with a "Human verification" page, which was saved as a .png and stopped every
                # later card on "cannot identify image file") is not kept.
                first = (x + y) % len(TILE_SERVERS)
                error: Any = None
                for server in TILE_SERVERS[first:] + TILE_SERVERS[:first]:
                    request = urllib.request.Request(f"{server}/{zoom}/{x}/{y}.png", headers={"User-Agent": "route-card-script/1.0"})
                    try:
                        with urllib.request.urlopen(request, timeout=60) as answer:
                            body = answer.read()
                    except Exception as problem:
                        error = problem
                        continue
                    if is_picture(body):
                        (cache / f"{zoom}_{x}_{y}.png").write_bytes(body)
                        missing.remove((x, y))
                        error = None
                        break
                    error = "the answer is not a picture"
                    time.sleep(0.1)
                if error is not None:
                    sys.stderr.write(f"no map tile {zoom}/{x}/{y} ({str(error)[:60]})\n")
                    break
                time.sleep(0.1)  # a public tile server: one at a time, unhurried
        if zoom == wanted:
            missing_at_wanted = [f"{zoom}_{x}_{y}" for x, y in missing]
        if not missing:
            used = zoom
            break
    if report is not None:
        report.update({"zoom_wanted": wanted, "zoom_used": used, "missing": missing_at_wanted, "tiles": str(cache)})
    if used is None:
        sys.stderr.write(f"no base map: {len(missing_at_wanted)} tiles of zoom {wanted} are not in {cache} and no lower zoom is whole\n")
        return None
    if used != wanted:
        sys.stderr.write(f"base map at zoom {used}, not {wanted}: {len(missing_at_wanted)} tiles of zoom {wanted} are not in {cache} "
                         f"({', '.join(missing_at_wanted[:4])}{' ...' if len(missing_at_wanted) > 4 else ''}); the map is softer\n")
    zoom = used
    x0, x1 = int(_tile_x(west, zoom)), int(_tile_x(east, zoom))
    y0, y1 = int(_tile_y(north, zoom)), int(_tile_y(south, zoom))
    sheet = Image.new("RGB", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256))
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            sheet.paste(Image.open(io.BytesIO(on_disk(zoom, x, y).read_bytes())).convert("RGB"), ((x - x0) * 256, (y - y0) * 256))
    tiles = np.asarray(sheet)
    left = int((_tile_x(west, zoom) - x0) * 256)
    right = max(left + 2, int((_tile_x(east, zoom) - x0) * 256))
    # Tiles are Mercator: rows are not even in latitude. Pick the row for each evenly spaced latitude.
    rows = max(2, int((_tile_y(south, zoom) - _tile_y(north, zoom)) * 256))
    lats = np.linspace(north, south, rows)
    picks = np.clip(((np.array([_tile_y(float(value), zoom) for value in lats]) - y0) * 256).astype(int), 0, tiles.shape[0] - 1)
    return tiles[picks][:, left:right]


def tile_summary(report: dict[str, Any]) -> dict[str, Any]:
    """A `basemap` report short enough to print: the missing tiles as a count and a range, not a list."""
    missing = report.get("missing", [])
    out = {key: value for key, value in report.items() if key != "missing"}
    out["missing"] = len(missing)
    if missing:
        parts = [[int(value) for value in name.split("_")] for name in missing]
        out["missing_tiles"] = (f"zoom {parts[0][0]}, x {min(p[1] for p in parts)} to {max(p[1] for p in parts)}, "
                                f"y {min(p[2] for p in parts)} to {max(p[2] for p in parts)}")
    return out


def _ease(share: float) -> float:
    share = min(1.0, max(0.0, share))
    return share * share * (3 - 2 * share)


CARDS_GONE = (
    "`route_card cards` is gone: it drew dark plates, a dashed border, the wrong type, no sound and its own climbing figure.\n"
    "The end-of-day card is `python -m route_animation.end_card --day N --ride <ride file> --out <file>`;\n"
    "a mid-day resupply card is the same command with `--to-km <km>`."
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m route_animation.route_card",
        description="The ride file's track, figures and place names. `track` and `facts` never touch the network; `places` and `stops` ask "
                    "OpenStreetMap once for the day's box and then answer from the caches beside the track (`--offline`: never ask).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("track", help="ride file -> track.json, and every place the rider doubled back. No network")
    one.add_argument("ride")
    one.add_argument("--out", required=True)
    one.add_argument("--from-km", type=float, default=None, help="keep the file from this distance (a file that holds two days)")
    one.add_argument("--to-km", type=float, default=None, help="keep the file up to this distance")
    two = sub.add_parser("places", help="what the map names at a distance along the ride. Network once, then `places.json` beside the track")
    two.add_argument("track")
    two.add_argument("--km", type=float, nargs="+", required=True)
    two.add_argument("--offline", action="store_true", help="never ask the network: answer from the caches beside the track")
    sub.add_parser("cards", help="gone: use `python -m route_animation.end_card` (`--to-km` for a mid-day card)")
    four = sub.add_parser("stops", help="where the rider stood still, and what the map has there. Network once, as `places`")
    four.add_argument("track")
    four.add_argument("--least", type=float, default=120.0, help="seconds")
    four.add_argument("--offline", action="store_true", help="never ask the network")
    five = sub.add_parser("facts", help="minute, clock, elevation, grade ahead and whether he stood, at a distance. No network")
    five.add_argument("track")
    five.add_argument("--km", type=float, nargs="+", required=True)
    given = list(sys.argv[1:] if argv is None else argv)
    if given and given[0] == "cards":  # whatever follows: the old command's arguments mean nothing now
        sys.stderr.write(CARDS_GONE + "\n")
        return 2
    args = parser.parse_args(given)
    if args.command == "track":
        track = load_track(args.ride)
        if args.from_km is not None or args.to_km is not None:
            track = cut_track(track, from_km=args.from_km, to_km=args.to_km)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(track), encoding="utf-8")
        json.dump({"points": len(track), "km": round(track[-1]["km"], 1), "hours": round(track[-1]["t"] / 3600, 2), "count_stops": count_end(track),
                   "backtracks": backtracks(track)}, sys.stdout, indent=1)
        sys.stdout.write("\n")
        return 0
    if Path(args.track).suffix.lower() in (".fit", ".gpx"):
        # TD-11: `stops <the day's .fit>` ended in a traceback out of the JSON reader.
        sys.stderr.write(f"{args.track} is a ride file. `{args.command}` reads the track that "
                         f"`python -m route_animation.route_card track \"{args.track}\" --out W/route/track.json` writes "
                         "(what the map answers is kept beside it): give it that track.json\n")
        return 2
    track = json.loads(Path(args.track).read_text(encoding="utf-8"))
    track = track if isinstance(track, list) else track.get("track") or track.get("rows")
    if args.command == "facts":
        json.dump([km_facts(track, km) for km in args.km], sys.stdout, indent=1, ensure_ascii=False)
        sys.stdout.write("\n")
        return 0
    folder = Path(args.track).parent
    if args.command == "places":
        json.dump(places_cached(track, args.km, folder, network=not args.offline), sys.stdout, indent=1, ensure_ascii=False)
        sys.stdout.write("\n")
        return 0
    stood = stops(track, least_s=args.least)
    named = places_cached(track, [row["km"] for row in stood], folder, network=not args.offline)
    json.dump([{**row, **place} for row, place in zip(stood, named)], sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
