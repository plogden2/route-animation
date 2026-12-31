"""The other riders of a race, from the race's Trackleaders page: where each one was along the day, and the place held.

Trackleaders keeps one file per rider with every tracker ping (position, time received, route mile). `fetch` saves
those files (the only command here that touches the network); `build` lays each rider's pings along the day's path and
writes `field.json`: seconds from the ride file's start and km along the path, per rider. The end-of-day card reads
it to draw the field as small dots and to show the place held as the day goes by.

```bash
python -m route_animation.riders fetch tourdivide26 --only "Grand Depart" Southbound        # -> data/riders/tourdivide26
python -m route_animation.riders build --race tourdivide26 --ride "E:/TD Ride Files/td_day_2.fit" --track W/route/track.json \
    --me Patrick_Ogden --out W/riders/field.json
```

The day's path is the race route up to where the day began (km below 0), the ride file's own line (km as the ride
file counts them), then the race route on to its end. So on any day of the race every rider has a distance: behind
the day's start, on the day's stretch, or past it. The place is the rank among all of them at that clock time. Only
riders on the day's own stretch are drawn; a rider who has not reached it yet is not on the map, as a rider who has
ridden off the far side of it is not.

A ping is every 10 minutes at best and can be an hour apart, so a rider's place between two pings is a straight line
in distance over time. "OF n RIDERS" is the field that started with him (every rider `fetch` saved for his start, and
him), not the riders still reporting on the day.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from route_animation.route_card import DATA

SITE = "https://trackleaders.com"
ZONES = {"PDT": -7, "MST": -7, "MDT": -6, "CST": -6, "CDT": -5, "PST": -8, "EDT": -4, "EST": -5, "UTC": 0, "GMT": 0}
OFF_PATH_KM = 3.0      # a ping farther than this from the path is not on it (a town off route, a bad fix)
FASTEST_KMH = 60.0     # no rider gains distance faster than this between two pings

_PING = re.compile(
    r"L\.marker\(\[(-?[\d.]+),(-?[\d.]+)\].*?received at: (\d\d):(\d\d):(\d\d) ([AP]M) \((\w+)\) (\d\d)/(\d\d)/(\d\d)(.*?)(?=L\.marker\(|\Z)",
    re.S,
)
_MILE = re.compile(r"Route mile ([\d.]+) (mi|ft)")


def parse_history(text: str) -> list[dict[str, float]]:
    """Every ping in a rider's history file: unix time, latitude, longitude and the route mile where the page gives one."""
    rows = []
    for match in _PING.finditer(text):
        lat, lon, hour, minute, second, half, zone, month, day, year, rest = match.groups()
        hour = int(hour) % 12 + (12 if half == "PM" else 0)
        stamp = datetime.datetime(2000 + int(year), int(month), int(day), hour, int(minute), int(second),
                                  tzinfo=datetime.timezone(datetime.timedelta(hours=ZONES[zone])))
        row = {"t": stamp.timestamp(), "lat": float(lat), "lon": float(lon)}
        mile = _MILE.search(rest)
        if mile:
            row["mile"] = float(mile.group(1)) / (5280.0 if mile.group(2) == "ft" else 1.0)
        rows.append(row)
    rows.sort(key=lambda row: row["t"])
    return rows


def parse_replay(text: str) -> dict[str, Any]:
    """The race's replay file: every rider's name and category, and the race's start time."""
    riders = [{"name": name, "category": category} for name, category in re.findall(r"racer\.name = '([^']*)';.*?racer\.cat = '([^']*)';", text, re.S)]
    start = re.search(r"raceStart = (\d+)", text)
    return {"riders": riders, "start": float(start.group(1)) if start else None}


def parse_route(text: str) -> list[tuple[float, float]]:
    """The race route (the first line in the route file) as (latitude, longitude)."""
    block = re.search(r"routepts0 = \[(.*?)\];", text, re.S)
    return [(float(a), float(b)) for a, b in re.findall(r"\[(-?[\d.]+),(-?[\d.]+)\]", block.group(1))] if block else []


def ride_start(path: Path | str) -> float:
    """Unix time of the first position in a ride file."""
    path = Path(path)
    if path.suffix.lower() == ".fit":
        import fitparse

        for message in fitparse.FitFile(str(path)).get_messages("record"):
            values = message.get_values()
            if values.get("position_lat") is not None and values.get("distance") is not None:
                return values["timestamp"].replace(tzinfo=datetime.timezone.utc).timestamp()
    else:
        # The first track point's time: a time before it is when the file was exported, not when the ride began.
        text = path.read_text(encoding="utf-8", errors="replace")
        stamp = re.search(r"<time>([^<]+)</time>", text[max(0, text.find("<trkpt")):])
        if stamp:
            when = datetime.datetime.fromisoformat(stamp.group(1).strip().replace("Z", "+00:00"))
            return (when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)).timestamp()
    raise ValueError(f"{path}: no timed position in the file")


def _km(lat_a, lon_a, lat_b, lon_b):
    squeeze = np.cos(np.radians((np.asarray(lat_a) + np.asarray(lat_b)) / 2))
    return np.hypot((np.asarray(lat_b) - lat_a) * 111.2, (np.asarray(lon_b) - lon_a) * 111.2 * squeeze)


def day_path(track: list[dict[str, float]], route: Sequence[tuple[float, float]] = (), *, beyond_km: float | None = None,
             behind_km: float | None = None, every_km: float = 0.05) -> dict[str, np.ndarray]:
    """The day's path: the race route up to the day's start, the ride file's line, then the race route to its end.

    Returns latitude, longitude and km along the path. From the day's start to its end the km are the ride file's
    own; before the start they are below 0 (riders who have not got there yet), past the end they run on (riders who
    went further). ``beyond_km`` and ``behind_km`` cut the two ends short; left out, the path is the whole race.
    """
    lat, lon, km = [track[0]["lat"]], [track[0]["lon"]], [track[0]["km"]]
    for row in track[1:]:
        if row["km"] - km[-1] >= every_km:
            lat.append(row["lat"]); lon.append(row["lon"]); km.append(row["km"])
    if km[-1] < track[-1]["km"]:
        lat.append(track[-1]["lat"]); lon.append(track[-1]["lon"]); km.append(track[-1]["km"])
    if len(route) > 1:
        r_lat, r_lon = np.array([p[0] for p in route]), np.array([p[1] for p in route])
        first = int(np.argmin(_km(lat[0], lon[0], r_lat, r_lon)))
        nearest = int(np.argmin(_km(lat[-1], lon[-1], r_lat, r_lon)))
        for index in range(nearest + 1, len(route)):
            step = max(0.001, float(_km(lat[-1], lon[-1], r_lat[index], r_lon[index])))
            if beyond_km is not None and km[-1] + step > track[-1]["km"] + beyond_km:
                break
            lat.append(float(r_lat[index])); lon.append(float(r_lon[index])); km.append(km[-1] + step)
        # Back along the route from the day's start. Each step is kept above zero so the km always rise.
        b_lat, b_lon, b_km = [], [], []
        here = (lat[0], lon[0], km[0])
        for index in range(first - 1, -1, -1):
            step = max(0.001, float(_km(here[0], here[1], r_lat[index], r_lon[index])))
            if behind_km is not None and track[0]["km"] - (here[2] - step) > behind_km:
                break
            here = (float(r_lat[index]), float(r_lon[index]), here[2] - step)
            b_lat.append(here[0]); b_lon.append(here[1]); b_km.append(here[2])
        lat, lon, km = b_lat[::-1] + lat, b_lon[::-1] + lon, b_km[::-1] + km
    return {"lat": np.array(lat), "lon": np.array(lon), "km": np.array(km)}


def start_line_km(path: dict[str, np.ndarray], route: Sequence[tuple[float, float]]) -> float | None:
    """Km along the path of the race's start line (the route's first point). None when the path does not reach it."""
    if not len(route):
        return None
    gaps = _km(route[0][0], route[0][1], path["lat"], path["lon"])
    index = int(np.argmin(gaps))
    return float(path["km"][index]) if gaps[index] <= OFF_PATH_KM else None


def along(path: dict[str, np.ndarray], pings: Sequence[dict[str, float]], since: float | None = None, start_km: float | None = None) -> list[tuple[float, float]]:
    """(time, km along the path) for the pings that are on the path.

    The path can pass close to itself, so each ping is looked for only ahead of the one before it (and a little behind,
    for a rider who turns back), no further than a rider could have gone in the time. ``since`` and ``start_km`` say
    when and where the race began on the path: a tracker's first ping is then looked for no further from the start
    line than its rider could be by then. Without them the first ping is looked for along the whole path.
    """
    found: list[tuple[float, float]] = []
    for ping in pings:
        if found:
            low = found[-1][1] - 5.0
            high = found[-1][1] + 5.0 + FASTEST_KMH * max(0.0, ping["t"] - found[-1][0]) / 3600.0
        elif since is not None and start_km is not None:
            low, high = start_km - 1.0, start_km + 5.0 + FASTEST_KMH * max(0.0, ping["t"] - since) / 3600.0
        else:
            low, high = float(path["km"][0]) - 1.0, float(path["km"][-1]) + 1.0
        a, b = np.searchsorted(path["km"], [low, high])
        if b <= a:
            continue
        gaps = _km(ping["lat"], ping["lon"], path["lat"][a:b], path["lon"][a:b])
        index = int(np.argmin(gaps))
        if gaps[index] > OFF_PATH_KM:
            continue
        found.append((ping["t"], float(path["km"][a + index])))
    return found


def build_field(path: dict[str, np.ndarray], histories: dict[str, list[dict[str, float]]], *, track_start: float, race_start: float,
                day_end: float, me: str = "", start_km: float | None = None) -> dict[str, Any]:
    """Each rider's distance over the day, in seconds from the ride file's start. `day_end` is unix time.

    ``start_km`` is where the race's start line is on the path (`start_line_km`). Everyone left it together at
    ``race_start``, so a tracker that first reports hours or days in is taken to have ridden from there at an even
    pace: the row is put at the start line, wherever on the path that is. Without ``start_km`` the start line is only
    known on the day the race starts (the day's own first km); on a later day no such row is added, and a rider is not
    in the field until the tracker's first report. (Before: the row was put at km 0 of the day on every day, which on
    Day Two said the field had been waiting in Fernie since the gun in Banff.)

    A rider row has `reported`: the tracker reported from the path between the ride file's start and its end. The
    field's `reported` is how many did. `asked` is every rider given, less him: "OF n RIDERS" is that plus one, the
    field that started (`Field.starters`).
    """
    if start_km is None and abs(track_start - race_start) <= 3600.0:
        start_km = float(path["km"][0])
    riders = []
    for name in sorted(histories):
        if name == me:
            continue
        pings = [ping for ping in histories[name] if race_start - 3600 <= ping["t"] <= day_end + 4 * 3600]
        rows = along(path, pings, since=race_start if start_km is not None else None, start_km=start_km)
        if not any(when <= day_end for when, _ in rows) or len(rows) < 2:
            continue
        reported = any(track_start <= when <= day_end for when, _ in rows)
        if start_km is not None and rows[0][0] > race_start and rows[0][1] > start_km + 0.5:
            rows.insert(0, (race_start, start_km))  # everyone left the start line together
        riders.append({"name": name, "t": [round(when - track_start, 1) for when, _ in rows], "km": [round(km, 3) for _, km in rows], "reported": reported})
    return {"track_start": track_start, "race_start": race_start, "riders": riders, "asked": len([n for n in histories if n != me]),
            "reported": sum(1 for rider in riders if rider["reported"])}


class Field:
    """The field at any moment of the day."""

    def __init__(self, data: dict[str, Any], path: dict[str, np.ndarray] | None = None):
        """`data["day_km"]` is the stretch of the path that is the day's own (the ride file's first and last km):
        riders on it are drawn. Left out, it is from km 0 to the end of the path."""
        self.data = data
        self.path = path
        self.rows = [(np.array(r["t"], dtype=float), np.array(r["km"], dtype=float)) for r in data["riders"]]
        self.first = np.array([t[0] for t, _ in self.rows]) if self.rows else np.zeros(0)
        self.reported = int(data.get("reported", len(self.rows)))  # a field.json from before the count was kept: every rider in it
        # "OF n RIDERS": everyone who started with him, himself counted (his note on TD-9 v1.9, 2026-12-26: "Update the
        # placements in the map animations (16/XXX to be the starting number of rider"). Until then it was the riders
        # whose tracker reported on the day, which shrinks as riders scratch: "16TH OF 154" on day nine of a field of 214.
        # ``asked`` is every rider of his start with a history file, less him; a field.json without it keeps the old count.
        self.starters = int(data["asked"]) + 1 if data.get("asked") is not None else self.reported + 1
        day_km = data.get("day_km") or (0.0, float(path["km"][-1]) if path is not None else float("inf"))
        self.day_km = (float(day_km[0]), float(day_km[1]))

    def __len__(self) -> int:
        return len(self.rows)

    def known(self, seconds: float) -> np.ndarray:
        """Which riders have a position at this moment: the tracker has reported by now (or the gun row stands in)."""
        return self.first <= seconds

    def km_at(self, seconds: float) -> np.ndarray:
        """Every rider's km along the path at this many seconds from the ride file's start."""
        return np.array([np.interp(seconds, t, km) for t, km in self.rows])

    def place(self, seconds: float, my_km: float) -> int:
        """1 for the lead: one more than the number of riders further along the race, on the map or not."""
        if not self.rows:
            return 1
        return 1 + int(((self.km_at(seconds) > my_km) & self.known(seconds)).sum())

    def where(self, seconds: float) -> tuple[np.ndarray, np.ndarray]:
        """Latitude and longitude of every rider who is on the day's own stretch at this moment."""
        if not self.rows:
            return np.zeros(0), np.zeros(0)
        km = self.km_at(seconds)
        km = km[self.known(seconds) & (km >= self.day_km[0]) & (km <= self.day_km[1])]
        return np.interp(km, self.path["km"], self.path["lat"]), np.interp(km, self.path["km"], self.path["lon"])


def load_field(path: Path | str) -> Field:
    """A `field.json` written by `build`, ready to draw."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Field(data, {key: np.array(values) for key, values in data["path"].items()})


def place_through_day(field: Field, track: list[dict[str, float]], *, every_s: float = 7200.0) -> list[dict[str, Any]]:
    """The place held every ``every_s`` seconds of the day and at its end: what the card will count through."""
    seconds = np.array([row["t"] for row in track])
    km = np.array([row["km"] for row in track])
    moments = [*np.arange(1800.0, float(seconds[-1]), every_s), float(seconds[-1])]
    return [{"hour": round(float(moment) / 3600.0, 2), "km": round(float(np.interp(moment, seconds, km)), 1),
             "place": field.place(float(moment), float(np.interp(moment, seconds, km)))} for moment in moments]


def ordinal(place: int) -> tuple[str, str]:
    """(16, "TH"), (1, "ST"), (22, "ND"), (13, "TH")."""
    tail = "TH" if 10 <= place % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(place % 10, "TH")
    return str(place), tail


def _get(url: str, target: Path) -> bool:
    done = subprocess.run(["curl", "-s", "-m", "120", "-A", "Mozilla/5.0", "-o", str(target), "-w", "%{http_code}", url], capture_output=True, text=True)
    return done.stdout.strip() == "200"


def fetch(race: str, folder: Path | str, *, only: Sequence[str] = (), pause_s: float = 1.0) -> dict[str, Any]:
    """Save the race's replay and route files and one history file per rider. A file already saved is not asked for again.

    The only thing in this module that touches the network."""
    folder = Path(folder)
    (folder / "full").mkdir(parents=True, exist_ok=True)
    for name in ("replay.js", "route.js"):
        if not (folder / name).exists():
            _get(f"{SITE}/spot/{race}/{name}", folder / name)
    replay = parse_replay((folder / "replay.js").read_text(encoding="utf-8", errors="replace"))
    wanted = [r["name"] for r in replay["riders"] if all(word in r["category"] for word in only)]
    missed = []
    for name in wanted:
        target = folder / "full" / f"{name}.js"
        if target.exists() and target.stat().st_size > 2000:
            continue
        if not _get(f"{SITE}/spot/{race}/{name}.js", target):
            missed.append(name)
        time.sleep(pause_s)
    return {"riders": len(wanted), "missed": missed}


def day_start(track: Sequence[dict[str, float]], ride: Path | str) -> float:
    """Unix time of the track's first point: the clock its ``t`` counts from.

    A track cut from a file that holds two days (`route_card track --from-km`) starts where the cut does, and its
    ``t`` counts from there; the ride file's own first point is the start of the day before.
    """
    if track and track[0].get("unix") is not None:
        return float(track[0]["unix"])
    return ride_start(ride)


def me_problem(me: str, histories: Any, *, no_me: bool = False) -> str:
    """Why the rider of the ride file cannot be left out of the field, or "". He is in the race: without his name his
    own tracker is counted against him (Day Two: "20TH OF 208" where he was 19th of 207)."""
    if no_me:
        return ""
    if not me:
        return "give --me <his tracker name> (or --day E/day.json with \"rider\"): without it his own tracker is one of the field (--no-me if he is not in this race)"
    if me not in histories:
        import difflib

        close = difflib.get_close_matches(me, list(histories), n=3, cutoff=0.5)
        return f"--me {me!r} is no rider's history file" + (f"; close: {', '.join(close)}" if close else "")
    return ""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m route_animation.riders", description="`fetch` asks Trackleaders (network); `build` reads only what was saved.")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("fetch", help="save every rider's history from the race's Trackleaders page (network)")
    one.add_argument("race", help="the page's name, as in trackleaders.com/<race>")
    one.add_argument("--out", default=None, help="default: data/riders/<race>")
    one.add_argument("--only", nargs="*", default=[], help="words a rider's category must hold (Grand Depart, Southbound)")
    two = sub.add_parser("build", help="lay the riders along the day's path: field.json (no network)")
    two.add_argument("--ride", required=True, help="the day's ride file, for its start time")
    two.add_argument("--track", default=None, help="track.json from `route_card track`; left out, the ride file is read")
    two.add_argument("--race", default=None, help="the race's name: the histories are read from data/riders/<race>")
    two.add_argument("--folder", default=None, help="the folder `fetch` wrote, when it is not data/riders/<race>")
    two.add_argument("--only", nargs="*", default=[])
    two.add_argument("--me", default="", help="the rider the ride file belongs to, as the page spells it (Patrick_Ogden); left out of the field. "
                                             "Default: `rider` in --day's day.json")
    two.add_argument("--day", default=None, help="E/day.json: its `rider` is --me")
    two.add_argument("--no-me", action="store_true", help="the ride file's rider is not in this race (otherwise --me is required)")
    two.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "fetch":
        sys.stdout.write(json.dumps(fetch(args.race, args.out or DATA / "riders" / args.race, only=args.only)) + "\n")
        return 0
    if not (args.folder or args.race):
        parser.error("give --race (data/riders/<race>) or --folder")
    folder = Path(args.folder) if args.folder else DATA / "riders" / args.race
    if not (folder / "replay.js").exists():
        parser.error(f"{folder} holds no saved race; run `python -m route_animation.riders fetch <race>` once (network)")
    if args.track:
        track = json.loads(Path(args.track).read_text(encoding="utf-8"))
        track = track if isinstance(track, list) else track.get("track") or track.get("rows")
    else:
        from route_animation.route_card import load_track

        track = load_track(args.ride)
    replay = parse_replay((folder / "replay.js").read_text(encoding="utf-8", errors="replace"))
    route = parse_route((folder / "route.js").read_text(encoding="utf-8", errors="replace"))
    names = [r["name"] for r in replay["riders"] if all(word in r["category"] for word in args.only)]
    histories = {}
    for name in names:
        file = folder / "full" / f"{name}.js"
        if file.exists():
            histories[name] = parse_history(file.read_text(encoding="utf-8", errors="replace"))
    me = args.me
    if not me and args.day:
        me = str(json.loads(Path(args.day).read_text(encoding="utf-8")).get("rider") or "")
    problem = me_problem(me, {*histories, *(file.stem for file in (folder / "full").glob("*.js"))}, no_me=args.no_me)
    if problem:
        parser.error(f"{problem} ({folder / 'full'})")
    path = day_path(track, route)
    start = day_start(track, args.ride)
    field = build_field(path, histories, track_start=start, race_start=replay["start"], day_end=start + track[-1]["t"], me=me,
                        start_km=start_line_km(path, route))
    field["day_km"] = [round(track[0]["km"], 3), round(track[-1]["km"], 3)]
    field["path"] = {key: [round(float(v), 6) for v in values] for key, values in path.items()}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(field), encoding="utf-8")
    drawn = Field(field, path)
    # A summary, not the field: the field is in --out (a page of JSON here buried the line that matters).
    places = place_through_day(drawn, track)
    sys.stdout.write(f"{len(field['riders'])} of {field['asked']} riders placed, {field['reported']} reported on the day (the card reads "
                     f"OF {drawn.starters} RIDERS, the field that started); the day starts {(start - replay['start']) / 3600.0:.1f} h after the gun, "
                     f"{int(len(drawn.where(0.0)[0]))} riders on the map then\n")
    sys.stdout.write("his place: " + ", ".join(f"{''.join(ordinal(row['place']))} at km {row['km']:.0f}" for row in places if row["place"] is not None) + "\n")
    sys.stdout.write(f"{args.out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
