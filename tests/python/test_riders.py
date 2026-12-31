"""The field from a race's tracker page: pings read, laid along the day's path, and the place held."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from route_animation import riders

PING = (
    "imarker{n} = L.marker([{lat},{lon}], {{icon: iconDot}}).addTo(map);imarker{n}.bindTooltip(\"x\");\n"
    "imarker{n}.bindPopup('<b>A_Rider (AR)</b> <br />Point #{n} received at: {clock} (MDT) 06/12/26 <br /> 5.8 mi traveled at 8.4 mph<br />Route mile {mile}<br />');"
)


def straight_track(km=100.0, hours=10.0, north=51.0):
    """Due south at an even pace, one row a minute."""
    rows = []
    for minute in range(int(hours * 60) + 1):
        done = km * minute / (hours * 60)
        rows.append({"t": minute * 60.0, "lat": north - done / 111.2, "lon": -115.0, "ele": 1000.0, "km": done})
    return rows


def at_km(km):
    """A position on the meridian the test race runs down, by km from latitude 51."""
    return {"lat": 51.0 - km / 111.2, "lon": -115.0}


class RidersTest(unittest.TestCase):
    def test_a_history_file_is_read(self):
        text = "function addHistoryPoints() {\n" + PING.format(n=1, lat=51.17416, lon=-115.57152, clock="07:08:47 AM", mile="0 ft") + \
            PING.format(n=2, lat=51.09948, lon=-115.51272, clock="12:49:46 PM", mile="5.6 mi")
        rows = riders.parse_history(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["t"], 1781269727.0)          # 07:08:47 MDT is 13:08:47 UTC
        self.assertEqual(rows[1]["t"] - rows[0]["t"], 5 * 3600 + 40 * 60 + 59)
        self.assertEqual((rows[1]["lat"], rows[1]["lon"], rows[1]["mile"]), (51.09948, -115.51272, 5.6))
        self.assertEqual(rows[0]["mile"], 0.0)

    def test_replay_and_route_files(self):
        replay = riders.parse_replay("racer.name = 'A_B';\n racer.initials = 'AB';\nracer.cat = ',,Grand Depart,Men,,Southbound,';\nraceStart = 1781269200; };")
        self.assertEqual(replay, {"riders": [{"name": "A_B", "category": ",,Grand Depart,Men,,Southbound,"}], "start": 1781269200.0})
        self.assertEqual(riders.parse_route("routepts0 = [\n[51.1,-115.5],[51.0,-115.4]]; routepts1 = [[1.0,2.0]];"), [(51.1, -115.5), (51.0, -115.4)])

    def test_the_path_runs_on_past_the_day(self):
        track = straight_track()
        route = [(51.0 - km / 111.2, -115.0) for km in range(0, 400, 10)]
        path = riders.day_path(track, route, beyond_km=50.0)
        self.assertAlmostEqual(float(path["km"][-1]), 150.0, delta=10.0)
        self.assertTrue((np.diff(path["km"]) > 0).all())
        # km up to the day's end are the ride file's own
        self.assertAlmostEqual(float(np.interp(60.0, path["km"], path["lat"])), 51.0 - 60.0 / 111.2, places=4)
        # left to itself the path is the whole race, to the route's last point
        self.assertAlmostEqual(float(riders.day_path(track, route)["km"][-1]), 390.0, delta=1.0)

    def test_the_path_runs_back_to_the_start_of_the_race(self):
        route = [(51.0 - km / 111.2, -115.0) for km in range(-200, 400, 10)]      # the race starts 200 km north of the day
        path = riders.day_path(straight_track(), route)
        self.assertAlmostEqual(float(path["km"][0]), -200.0, delta=1.0)
        self.assertTrue((np.diff(path["km"]) > 0).all())
        self.assertAlmostEqual(float(np.interp(-100.0, path["km"], path["lat"])), 51.0 + 100.0 / 111.2, places=3)
        self.assertAlmostEqual(riders.start_line_km(path, route), -200.0, delta=1.0)
        self.assertAlmostEqual(float(riders.day_path(straight_track(), route, behind_km=50.0)["km"][0]), -50.0, delta=10.0)
        # a path that does not reach the start line says so
        self.assertIsNone(riders.start_line_km(riders.day_path(straight_track()), route))

    def test_pings_off_the_path_are_dropped(self):
        path = riders.day_path(straight_track())
        pings = [{"t": 0.0, "lat": 51.0, "lon": -115.0}, {"t": 3600.0, "lat": 51.0 - 12 / 111.2, "lon": -115.0},
                 {"t": 5400.0, "lat": 51.0 - 15 / 111.2, "lon": -114.0},          # 70 km to the east
                 {"t": 7200.0, "lat": 51.0 - 30 / 111.2, "lon": -115.001}]
        found = riders.along(path, pings)
        self.assertEqual([round(km) for _, km in found], [0, 12, 30])

    def test_place_through_the_day(self):
        track = straight_track()                      # 10 km/h
        path = riders.day_path(track)
        start = 1_000_000.0

        def history(speed, hours=10):
            return [{"t": start + h * 3600.0, "lat": 51.0 - min(100.0, speed * h) / 111.2, "lon": -115.0} for h in range(hours + 1)]

        histories = {"fast": history(14.0), "slow": history(6.0), "me": history(10.0), "no_tracker": [],
                     "late": [{"t": start + 6 * 3600.0, "lat": 51.0 - 72 / 111.2, "lon": -115.0}, {"t": start + 7 * 3600.0, "lat": 51.0 - 72 / 111.2, "lon": -115.0}]}
        data = riders.build_field(path, histories, track_start=start, race_start=start, day_end=start + 36000.0, me="me")
        self.assertEqual([r["name"] for r in data["riders"]], ["fast", "late", "slow"])
        self.assertEqual(data["asked"], 4)
        self.assertEqual(data["reported"], 3)
        field = riders.Field(data, path)
        # "late" has no ping until hour 6 at km 72: on the day the race starts, taken to have left with the rest, 12 km/h, then stopped
        self.assertEqual(field.place(3 * 3600.0, 30.0), 3)
        self.assertEqual(field.place(9 * 3600.0, 90.0), 2)       # past "late" at km 72; "fast" is home
        lat, lon = field.where(5 * 3600.0)
        self.assertAlmostEqual(float(lat[0]), 51.0 - 70.0 / 111.2, places=3)

    def test_ordinals(self):
        self.assertEqual([riders.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 103, 111)],
                         [("1", "ST"), ("2", "ND"), ("3", "RD"), ("4", "TH"), ("11", "TH"), ("12", "TH"), ("13", "TH"), ("21", "ST"), ("22", "ND"), ("103", "RD"), ("111", "TH")])

    def test_a_gpx_ride_starts_at_its_first_track_point_not_at_its_export_time(self):
        text = ('<gpx><metadata><time>2026-07-10T09:00:00Z</time></metadata><trk><trkseg>'
                '<trkpt lat="46.5" lon="-112.0"><ele>1200</ele><time>2026-06-16T10:19:00Z</time></trkpt></trkseg></trk></gpx>')
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "day.gpx"
            file.write_text(text, encoding="utf-8")
            self.assertEqual(riders.ride_start(file), 1781605140.0)


class BuildCommandTest(unittest.TestCase):
    """`riders build` from saved files: his own tracker is left out, and a cut track keeps the clock of its first point."""

    GUN = 1781269200.0                       # 07:00 MDT, 06/12/26

    def write_race(self, folder: Path) -> None:
        import json

        (folder / "full").mkdir(parents=True)
        (folder / "replay.js").write_text("racer.name = 'A_Rider';\n racer.cat = ',Grand Depart,';\nracer.name = 'Me_Myself';\n racer.cat = ',Grand Depart,';\n"
                                          f"raceStart = {int(self.GUN)}; }};", encoding="utf-8")
        (folder / "route.js").write_text("routepts0 = [\n[51.0,-115.0],[50.0,-115.0]];", encoding="utf-8")
        for name in ("A_Rider", "Me_Myself"):
            pings = PING.format(n=1, lat=51.0 - 5 / 111.2, lon=-115.0, clock="08:30:00 AM", mile="3 mi") + \
                PING.format(n=2, lat=51.0 - 20 / 111.2, lon=-115.0, clock="10:00:00 AM", mile="12 mi")
            (folder / "full" / f"{name}.js").write_text("x" * 2000 + pings, encoding="utf-8")
        # A track cut from a two-day file: its t counts from the cut, an hour after the file's own first point.
        track = [{**row, "unix": self.GUN + 3600.0 + row["t"]} for row in straight_track()]
        (folder / "track.json").write_text(json.dumps(track), encoding="utf-8")

    def run_build(self, folder: Path, *extra: str):
        import contextlib
        import io
        import json

        said, printed = io.StringIO(), io.StringIO()
        self.printed = printed
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(said):
            try:
                code = riders.main(["build", "--ride", str(folder / "no_such.fit"), "--track", str(folder / "track.json"), "--folder", str(folder),
                                    "--out", str(folder / "field.json"), *extra])
            except SystemExit as stop:
                code = stop.code
        field = json.loads((folder / "field.json").read_text(encoding="utf-8")) if code == 0 else None
        return code, said.getvalue(), field

    def test_his_own_tracker_is_never_in_the_field(self):
        import json

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            self.write_race(folder)
            code, said, _ = self.run_build(folder)
            self.assertEqual(code, 2)                                              # no --me: refused, not 20TH OF 208
            self.assertIn("--me", said)
            code, said, _ = self.run_build(folder, "--me", "Me_Myslef")
            self.assertEqual(code, 2)
            self.assertIn("Me_Myself", said)                                       # a misspelt name is refused, with the close one
            (folder / "day.json").write_text(json.dumps({"project": "ZZ-2", "rider": "Me_Myself", "sources": []}), encoding="utf-8")
            code, _said, field = self.run_build(folder, "--day", str(folder / "day.json"))
            self.assertEqual(code, 0)
            self.assertEqual([row["name"] for row in field["riders"]], ["A_Rider"])
            self.assertEqual(field["track_start"], self.GUN + 3600.0)              # the cut's first point, not the file's start
            code, _said, field = self.run_build(folder, "--no-me")
            self.assertEqual(len(field["riders"]), 2)
            # It prints a summary and the path, not the field (before: a page of JSON).
            lines = self.printed.getvalue().splitlines()
            self.assertEqual(len(lines), 3, lines)
            self.assertIn("2 of 2 riders placed", lines[0])
            self.assertTrue(lines[1].startswith("his place: "))
            self.assertEqual(lines[2], str(folder / "field.json"))


class MidRaceDayTest(unittest.TestCase):
    """A day that starts 200 km and 20 hours into the race: the field is spread out on both sides of the rider."""

    START = 2_000_000.0            # the day's ride file starts here
    GUN = START - 20 * 3600.0      # the race began 20 hours earlier, 200 km up the route

    def setUp(self):
        self.track = straight_track()                                              # the day: km 0 to 100, 10 km/h
        self.route = [(51.0 - km / 111.2, -115.0) for km in range(-200, 600, 5)]
        self.path = riders.day_path(self.track, self.route)
        hours = lambda h: self.START + h * 3600.0
        self.histories = {
            # 30 km up the road when the day starts, then steady
            "ahead": [{"t": hours(-2), **at_km(10.0)}, {"t": hours(0), **at_km(30.0)}, {"t": hours(10), **at_km(140.0)}],
            # 40 km short of the day's start when it starts; reaches it 4 hours in
            "behind": [{"t": hours(-3), **at_km(-70.0)}, {"t": hours(0), **at_km(-40.0)}, {"t": hours(4), **at_km(0.0)}, {"t": hours(10), **at_km(60.0)}],
            # no report at all until 8 hours into the day, at km 28: this rider was behind all along
            "late_tracker": [{"t": hours(8), **at_km(28.0)}, {"t": hours(9), **at_km(36.0)}],
            # left the race the day before, 80 km back: the tracker is off today
            "scratched": [{"t": hours(-12), **at_km(-110.0)}, {"t": hours(-11), **at_km(-80.0)}],
            "no_tracker": [],
            "me": [{"t": hours(0), **at_km(0.0)}, {"t": hours(10), **at_km(100.0)}],
        }
        self.data = riders.build_field(self.path, self.histories, track_start=self.START, race_start=self.GUN, day_end=self.START + 36000.0, me="me",
                                       start_km=riders.start_line_km(self.path, self.route))
        self.data["day_km"] = [0.0, 100.0]
        self.field = riders.Field(self.data, self.path)

    def test_nobody_is_parked_at_the_start_of_the_day(self):
        lat, _lon = self.field.where(0.0)
        self.assertEqual(len(lat), 1)                                              # only "ahead" is on today's stretch
        self.assertAlmostEqual(float(lat[0]), 51.0 - 30.0 / 111.2, places=3)
        self.assertEqual(len(self.field.where(4.2 * 3600.0)[0]), 2)                # "behind" has ridden onto it by hour 4.2 (km 2)
        late = self.field.where(8.5 * 3600.0)[0]
        self.assertEqual(len(late), 2)                                             # the late tracker is on it now; "ahead" has ridden off its far end

    def test_a_rider_who_is_behind_is_never_counted_ahead(self):
        # At the first frame only "ahead" is in front. Before: the late tracker was put at km 0 at the gun and drawn 20 km up the road.
        self.assertEqual(self.field.place(0.0, 0.0), 2)
        names = [r["name"] for r in self.data["riders"]]
        late = self.field.km_at(0.0)[names.index("late_tracker")]
        self.assertLess(late, 0.0)                                                 # an even pace from the start line puts this rider behind
        self.assertEqual(self.field.place(5 * 3600.0, 50.0), 2)
        self.assertEqual(self.field.place(9.9 * 3600.0, 99.0), 2)

    def test_the_place_counts_riders_who_have_left_the_map(self):
        self.field.day_km = (0.0, 100.0)
        self.assertEqual(len(self.field.where(9.5 * 3600.0)[0]), 2)                # "ahead" is past km 100: off today's map
        self.assertEqual(self.field.place(9.5 * 3600.0, 95.0), 2)                  # and still ahead

    def test_the_count_is_the_riders_whose_tracker_reported_that_day(self):
        self.assertEqual([r["name"] for r in self.data["riders"]], ["ahead", "behind", "late_tracker", "scratched"])
        self.assertEqual({r["name"]: r["reported"] for r in self.data["riders"]}, {"ahead": True, "behind": True, "late_tracker": True, "scratched": False})
        self.assertEqual(self.data["reported"], 3)
        self.assertEqual(self.field.reported, 3)
        self.assertEqual(self.data["asked"], 5)
        # The card reads OF 6 RIDERS: the five who started with him and him (his note on TD-9 v1.9), not the three
        # whose tracker reported that day and him.
        self.assertEqual(self.field.starters, 6)
        self.assertEqual(riders.Field({**self.data, "asked": None}, self.field.path).starters, 4)   # an old field.json

    def test_without_the_route_no_start_row_is_invented_after_day_one(self):
        day_only = riders.day_path(self.track)
        data = riders.build_field(day_only, self.histories, track_start=self.START, race_start=self.GUN, day_end=self.START + 36000.0, me="me")
        names = [r["name"] for r in data["riders"]]
        self.assertIn("late_tracker", names)
        row = data["riders"][names.index("late_tracker")]
        self.assertEqual(row["km"][0], 28.0)                                       # no (gun, km 0) row in front of the first report
        field = riders.Field(data, day_only)
        self.assertEqual(field.place(0.0, 0.0), 2)                                 # unknown until the first report, so not counted ahead
        self.assertEqual(len(field.where(0.0)[0]), 1)

    def test_an_old_field_file_still_reads(self):
        old = {"track_start": 0.0, "race_start": 0.0, "riders": [{"name": "a", "t": [0.0, 10.0], "km": [0.0, 5.0]}]}
        field = riders.Field(old, riders.day_path(self.track))
        self.assertEqual(field.reported, 1)
        self.assertEqual(field.place(5.0, 1.0), 2)

    def test_the_place_through_the_day_is_listed(self):
        rows = riders.place_through_day(self.field, self.track, every_s=3 * 3600.0)
        self.assertEqual([row["place"] for row in rows], [2, 2, 2, 2, 2])
        self.assertEqual(rows[-1]["km"], 100.0)


if __name__ == "__main__":
    unittest.main()
