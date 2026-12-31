"""The whole route from the folder of ride files, and one day's figures from its ride file.

```bash
python -m route_animation.route_data build --rides "E:/TD Ride Files" --out route_animation/assets/route
python -m route_animation.route_data figures "E:/TD Ride Files/td_day_2.fit" --day 2
```

`build` reads every ride file once and writes what every day's graphics share:

- `days.json`: the route by day, each day about 600 `[lon, lat]` points. The minimap on the end card, the opening
  map of a day and the thumbnail read it. Its shape is fixed: a key per ride file (the first day the file covers).
- `days_table.json`: per ride file, the days it covers, its figures, its start and end clock, and for a file that
  holds two days the point where the night was spent.
- `box.json`: the frame of the whole-route map, and `borders.json`: the state and province lines the route crosses.
- the whole-route map picture, when its tiles are on disk (or with `--fetch`).

`figures` prints the day's figures as one JSON: the title, the description, the end card and the thumbnail all take
their numbers from it, so they cannot disagree. The end card counts to exactly these.

Neither command touches the network unless `build --fetch` is given (map tiles only).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Sequence

from route_animation.route_card import (DATA, LOCAL_UTC_OFFSET_H, LOCAL_ZONE, ROUTE_ASSETS, _meters, _stands, arrival, basemap, cut_track, day_figures, read_ride,
                                   tile_folder)
from route_animation.route_style import day_title

# The frame of the whole-route map (3840x2160): the Tour Divide, with the route 64% of the way across so cards have
# the left of the frame. These are the numbers the Day One opening map was drawn with.
SOUTH, NORTH = 29.6, 52.9
ROUTE_LON, ROUTE_X = -110.8, 0.64
MAP_SIZE = (3840, 2160)
NATURAL_EARTH = DATA / "ne" / "ne_50m_admin_1_states_provinces.geojson"
BASE_PICTURE = DATA / "route" / "basemap.png"
# A file is taken to hold two days when a day number is missing after it and the next file starts where it ends.
JOINS_WITHIN_M = 2000.0
# The night inside a file that holds two days: its longest stand, when that is at least this long (day 13's was a 1.5 h nap).
NIGHT_S = 3600.0


def ride_files(folder: Path | str) -> list[dict[str, Any]]:
    """The ride files of a folder in day order: `{"day", "path"}`. A byte-for-byte copy of another file is left out.

    The day is the first number in the file's name (`td_day_13.fit`). Of two identical files the shorter name is
    kept (`td_day_13.fit`, not `td_day_13_dup.fit`). Two different files for one day is an error.
    """
    found: dict[str, Path] = {}
    for path in sorted(Path(folder).iterdir(), key=lambda p: (len(p.name), p.name)):
        if path.suffix.lower() not in {".fit", ".gpx"} or not re.search(r"\d+", path.stem):
            continue
        found.setdefault(hashlib.md5(path.read_bytes()).hexdigest(), path)
    rows = sorted(({"day": int(re.search(r"\d+", path.stem).group(0)), "path": path} for path in found.values()), key=lambda row: row["day"])
    for a, b in zip(rows, rows[1:]):
        if a["day"] == b["day"]:
            raise ValueError(f"two different ride files for day {a['day']}: {a['path'].name} and {b['path'].name}")
    return rows


def simplify(track: list[dict[str, float]], about: int = 600) -> list[list[float]]:
    """A track as about ``about`` `[lon, lat]` points to four decimals (11 m): enough for a map of the whole route."""
    step = max(1, len(track) // about)
    rows = track[::step]
    if rows[-1] is not track[-1]:
        rows = rows + [track[-1]]
    return [[round(row["lon"], 4), round(row["lat"], 4)] for row in rows]


def nights(track: list[dict[str, float]], count: int) -> list[dict[str, float]]:
    """The ``count`` longest stands of an hour or more, in ride order: where a file that holds several days was slept in."""
    stands = sorted(_stands(track, NIGHT_S), key=lambda pair: track[pair[1]]["t"] - track[pair[0]]["t"], reverse=True)[:count]
    return [{"km": round(track[first]["km"], 2), "stood_h": round((track[last]["t"] - track[first]["t"]) / 3600.0, 2), "row": first}
            for first, last in sorted(stands)]


def route_box(*, south: float = SOUTH, north: float = NORTH, route_lon: float = ROUTE_LON, route_x: float = ROUTE_X, size: tuple[int, int] = MAP_SIZE) -> dict[str, float]:
    """West, east, south and north of the whole-route map: the latitudes given, as wide as the frame is, with
    ``route_lon`` at ``route_x`` of the way across."""
    half_w = (north - south) / 2 * (size[0] / size[1]) / math.cos(math.radians((south + north) / 2))
    west = route_lon - route_x * 2 * half_w
    return {"west": west, "east": west + 2 * half_w, "south": south, "north": north}


def natural_earth_borders(path: Path | str, points: Sequence[Sequence[float]], *, pad_deg: float = 3.0) -> dict[str, Any]:
    """The outlines of the states and provinces a route crosses, from a Natural Earth admin-1 file, near the route.

    ``points`` are `[lon, lat]`. Each line is `[lat, lon]` points, as in `map_features.json`. The lines are 1:50m
    data, within about a kilometre of the true border: the stand-in when a day has no OpenStreetMap borders on disk.
    """
    from matplotlib.path import Path as Outline

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    lons, lats = [p[0] for p in points], [p[1] for p in points]
    west, east, south, north = min(lons) - pad_deg, max(lons) + pad_deg, min(lats) - pad_deg, max(lats) + pad_deg
    names, lines = [], []
    for feature in data["features"]:
        geometry = feature.get("geometry") or {}
        polygons = [geometry["coordinates"]] if geometry.get("type") == "Polygon" else geometry.get("coordinates", []) if geometry.get("type") == "MultiPolygon" else []
        crossed = [polygon for polygon in polygons if Outline([p[:2] for p in polygon[0]]).contains_points(list(zip(lons, lats))).any()]
        if not crossed:
            continue
        names.append(feature["properties"].get("name"))
        for polygon in crossed:
            run: list[list[float]] = []
            for lon, lat in (p[:2] for p in polygon[0]):
                if west <= lon <= east and south <= lat <= north:
                    run.append([round(lat, 4), round(lon, 4)])
                else:
                    if len(run) >= 2:
                        lines.append(run)
                    run = []
            if len(run) >= 2:
                lines.append(run)
    return {"source": "Natural Earth 1:50m admin-1 states and provinces (public domain)", "states": names, "lines": lines}


def build(rides: Path | str, out: Path | str, *, base_picture: Path | str | None = BASE_PICTURE, tiles: Path | str | None = None, fetch: bool = False,
          natural_earth: Path | str | None = NATURAL_EARTH, about: int = 600, box: dict[str, float] | None = None) -> dict[str, Any]:
    """Write `days.json`, `days_table.json`, `box.json`, `borders.json` into ``out`` and the map picture to ``base_picture``.

    In `days_table.json` each day's `hours` is clock time from the first position to where the count stops, the
    stops counted (`elapsed`); `moving_hours` is the moving time (`moving`), what the card shows as RIDING and the
    title's hours give."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = ride_files(rides)
    days: dict[str, list[list[float]]] = {}
    table: list[dict[str, Any]] = []
    tracks = []
    for row in files:
        track, offset = read_ride(row["path"])
        tracks.append(track)
        figures = day_figures(track, utc_offset_h=LOCAL_UTC_OFFSET_H if offset is None else offset, zone=_zone(offset))
        days[str(row["day"])] = simplify(track, about)
        table.append({"day": row["day"], "covers": [row["day"]], "file": row["path"].name, "points": len(days[str(row["day"])]),
                      **{key: figures[key] for key in ("km", "miles", "elapsed", "moving", "climb_m", "climb_ft", "lowest_m", "highest_m")},
                      # `hours` is clock time from the first position to where the count stops (the stops counted);
                      # `moving_hours` leaves the stops out, as the card's RIDING figure and the title's hours do.
                      "hours": round(figures["elapsed_s"] / 3600.0, 2), "moving_hours": round(figures["moving_s"] / 3600.0, 2), "start_clock": figures["start"]["clock"], "end_clock": figures["end"]["clock"],
                      "start": [figures["start"]["lat"], figures["start"]["lon"]], "end": [figures["end"]["lat"], figures["end"]["lon"]],
                      "file_km": figures["file"]["km"], "file_end_clock": figures["file"]["end_clock"]})
        sys.stderr.write(f"day {row['day']}: {row['path'].name} {figures['file']['km']} km\n")
    gaps = []
    for index, (row, track) in enumerate(zip(table, tracks)):
        if index:
            before, after = tracks[index - 1][-1], track[0]
            row["from_previous_m"] = round(_meters((before["lat"], before["lon"]), (after["lat"], after["lon"])))
        if index + 1 < len(table) and table[index + 1]["day"] > row["day"] + 1:
            missing = list(range(row["day"] + 1, table[index + 1]["day"]))
            ends, starts = track[-1], tracks[index + 1][0]
            if _meters((ends["lat"], ends["lon"]), (starts["lat"], starts["lon"])) <= JOINS_WITHIN_M:
                # No file for these days, and no hole in the route: this file holds them too.
                row["covers"] = [row["day"], *missing]
                slept = nights(track, len(missing))
                row["nights"] = [{"km": night["km"], "stood_h": night["stood_h"]} for night in slept]
                # Where each covered day starts in this file's simplified points.
                step = max(1, len(track) // about)
                row["parts"] = {str(day): min(len(days[str(row["day"])]) - 1, night["row"] // step) for day, night in zip(missing, slept)}
            else:
                gaps += missing
    box = box or route_box()
    (out / "days.json").write_text(json.dumps(days), encoding="utf-8")
    (out / "days_table.json").write_text(json.dumps({"days": table, "no_ride_file": gaps}, indent=1), encoding="utf-8")
    (out / "box.json").write_text(json.dumps(box), encoding="utf-8")
    done: dict[str, Any] = {"out": str(out), "days": [row["covers"] for row in table], "no_ride_file": gaps, "km": round(sum(row["file_km"] for row in table), 1)}
    if natural_earth is not None and Path(natural_earth).exists():
        every = [point for key in sorted(days, key=int) for point in days[key]]
        borders = natural_earth_borders(natural_earth, every)
        (out / "borders.json").write_text(json.dumps(borders), encoding="utf-8")
        done["borders"] = borders["states"]
    else:
        done["borders"] = f"not written: {natural_earth} is missing"
    if base_picture is not None:
        report: dict[str, Any] = {}
        picture = basemap(box["west"], box["east"], box["south"], box["north"], 4200, tiles, network=fetch, max_tiles=420, report=report)
        if picture is None or report.get("zoom_used") != report.get("zoom_wanted"):
            done["base_picture"] = f"not written: {len(report.get('missing', []))} tiles of zoom {report.get('zoom_wanted')} are not in {report.get('tiles')} (pass --fetch)"
        else:
            from PIL import Image

            Path(base_picture).parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(picture[:, :, :3]).resize(MAP_SIZE, Image.LANCZOS).save(str(base_picture))
            done["base_picture"] = str(base_picture)
    return done


def _zone(offset: float | None) -> str:
    if offset is None or offset == LOCAL_UTC_OFFSET_H:
        return LOCAL_ZONE
    return f"UTC{offset:+g}"


def load_days(folder: Path | str = ROUTE_ASSETS) -> tuple[dict[str, list[list[float]]], list[dict[str, Any]]]:
    """`days.json` and the rows of `days_table.json` (an empty list when there is no table: every key is one day)."""
    folder = Path(folder)
    days = json.loads((folder / "days.json").read_text(encoding="utf-8"))
    table_file = folder / "days_table.json"
    table = json.loads(table_file.read_text(encoding="utf-8"))["days"] if table_file.exists() else []
    return days, table


def day_points(days: dict[str, list[list[float]]], table: list[dict[str, Any]], day: int) -> dict[str, list[list[float]]]:
    """The route split for one day: `ridden` (every day before it), `today` (its own stretch), `ahead` (the rest).

    Each is a list of `[lon, lat]`. A day with no ride file of its own (day 14, inside day 13's file) is the part of
    that file after the night; the days before it get the part before.
    """
    keys = sorted(days, key=int)
    home = None
    for row in table:
        if day in row.get("covers", [row["day"]]):
            home = row
    key = str(home["day"]) if home else str(day)
    if key not in days:
        raise ValueError(f"no ride file covers day {day} (days.json has {', '.join(keys)})")
    points = days[key]
    first, last = 0, len(points)
    if home and len(home.get("covers", [])) > 1 and home.get("parts"):
        cuts = [0, *[home["parts"][str(covered)] for covered in home["covers"][1:] if str(covered) in home["parts"]], len(points)]
        index = home["covers"].index(day)
        if index + 1 < len(cuts):
            first, last = cuts[index], min(len(points), cuts[index + 1] + 1)
    ridden = [point for other in keys if int(other) < int(key) for point in days[other]] + points[: first + 1 if first else 0]
    ahead = points[last - 1 :] if last < len(points) else []
    ahead = ahead + [point for other in keys if int(other) > int(key) for point in days[other]]
    return {"ridden": ridden, "today": points[first:last], "ahead": ahead}


def trip_miles_before(day: int, table: Sequence[dict[str, Any]]) -> float:
    """The miles of the trip ridden before ``day`` starts: the sum of the earlier days' counts in ``days_table.json``.

    His note of 2026-12-09: "For all future videos include total milage for the trip at the start and end animation".
    Each day's miles are where its own count stops, the figure its end card shows, so the total at the end of a day
    is this plus that card's miles, and it is the next day's figure here. Refused, with the days named, when a day
    before it has no ride file, or when ``day`` shares a ride file with the day before (day 14 is inside day 13's):
    the miles ridden before that night are not in the table and are given by hand.
    """
    total = 0.0
    covered: set[int] = set()
    for row in table:
        covers = [int(one) for one in row.get("covers", [row["day"]])]
        if max(covers) < day:
            total += float(row["miles"])
            covered.update(covers)
        elif min(covers) < day:
            raise ValueError(f"day {day} shares the ride file {row.get('file')} with day {min(covers)}: the miles ridden before that night are not in "
                             "days_table.json. Give the trip's miles before the day by hand (--trip-before)")
    missing = [number for number in range(1, day) if number not in covered]
    if missing:
        raise ValueError(f"no ride file in days_table.json for day {', '.join(str(number) for number in missing)}: the trip's miles before day {day} "
                         "cannot be summed. Give them by hand (--trip-before)")
    return round(total, 1)


def figures(ride: Path | str, *, day: int | None = None, end_km: float | None = None, from_km: float | None = None, to_km: float | None = None) -> dict[str, Any]:
    """One day's figures from its ride file (``route_data figures``): distance, time, climbing, start and end clock."""
    track, offset = read_ride(ride)
    came = None
    if from_km is not None:
        track = cut_track(track, from_km=from_km)
    if to_km is not None:
        # The count stops where he arrived at the stop at ``to_km``, as the end card counts (``route_card.arrival``),
        # not at the last stand before ``to_km`` (``count_end`` on the cut track): the two disagreed.
        stop_at = float(to_km) - (float(from_km) if from_km is not None else 0.0)
        if end_km is None:
            came = arrival(track, stop_at)
            end_km = came["km"]
        track = cut_track(track, to_km=track[0]["km"] + stop_at)
    found = day_figures(track, end_km=end_km, utc_offset_h=LOCAL_UTC_OFFSET_H if offset is None else offset, zone=_zone(offset))
    if came is not None:
        found["count_stops"] = {"km": found["count_stops"]["km"], "why": f"to km {float(to_km):.1f}: {came['why']}"}
    if day is not None:
        found = {"day": day, "title": day_title(day), "thumbnail": f"DAY {day}", **found}
    return {"ride": str(ride), **found}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.route_data", description="The whole route from the ride files, and a day's figures. "
                                     "No network unless `build --fetch` (map tiles).")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("build", help="every ride file -> days.json, days_table.json, box.json, borders.json and the whole-route map picture")
    one.add_argument("--rides", required=True, help="the folder of ride files (.fit, .gpx), named with their day number")
    one.add_argument("--out", default=str(ROUTE_ASSETS), help="where the small files go (committed)")
    one.add_argument("--base-picture", default=str(BASE_PICTURE), help="the whole-route map picture (11 MB: local data, not committed)")
    one.add_argument("--no-picture", action="store_true", help="leave the map picture alone")
    one.add_argument("--tiles", default=None, help=f"the map tile folder; default: {tile_folder()}")
    one.add_argument("--fetch", action="store_true", help="fetch map tiles that are not on disk (network)")
    one.add_argument("--natural-earth", default=str(NATURAL_EARTH), help="Natural Earth admin-1 geojson, for borders.json")
    two = sub.add_parser("figures", help="one day's figures as JSON, for the title, the description, the end card and the thumbnail")
    two.add_argument("ride", help="the day's ride file")
    two.add_argument("--day", type=int, default=None, help="the day of the tour, for the names in the output")
    two.add_argument("--end-km", type=float, default=None, help="where the day's count stops, when it is not where the riding stops")
    two.add_argument("--from-km", type=float, default=None, help="a ride file that holds two days: this day's first km in it")
    two.add_argument("--to-km", type=float, default=None, help="and its last")
    two.add_argument("--out", default=None, help="also write the JSON here")
    args = parser.parse_args(argv)
    if args.command == "build":
        done = build(args.rides, args.out, base_picture=None if args.no_picture else args.base_picture, tiles=args.tiles, fetch=args.fetch,
                     natural_earth=args.natural_earth)
        json.dump(done, sys.stdout, indent=1)
        sys.stdout.write("\n")
        return 0
    text = json.dumps(figures(args.ride, day=args.day, end_km=args.end_km, from_km=args.from_km, to_km=args.to_km), indent=1)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
