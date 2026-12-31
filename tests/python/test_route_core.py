"""Core Python route animation tests: ride files, tracks, figures, places, tiles, style, and audio beds."""

from __future__ import annotations

import contextlib
import datetime
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from route_animation import audio_bed, route_card, route_data, route_style


def write_gpx(path: Path, rows, *, export_time: str | None = None) -> Path:
    """rows: (lat, lon, ele or None, seconds from 2026-06-12 12:00 UTC)."""
    base = datetime.datetime(2026, 6, 12, 12, 0, tzinfo=datetime.timezone.utc)
    points = []
    for lat, lon, ele, seconds in rows:
        stamp = (base + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        points.append(
            f'<trkpt lat="{lat:.6f}" lon="{lon:.6f}">'
            + (f"<ele>{ele}</ele>" if ele is not None else "")
            + f"<time>{stamp}</time></trkpt>"
        )
    head = f"<metadata><time>{export_time}</time></metadata>" if export_time else ""
    path.write_text(f'<?xml version="1.0"?><gpx>{head}<trk><trkseg>{"".join(points)}</trkseg></trk></gpx>', encoding="utf-8")
    return path


def leg(lat0, km, *, start_s=0, minutes=120, ele=1000.0, nap_at=None, nap_s=0):
    """Due south from ``lat0`` for ``km`` at an even pace, a point every 20 s, with an optional stand part way."""
    rows, extra = [], 0
    count = minutes * 3
    for index in range(count + 1):
        done = km * index / count
        rows.append((lat0 - done / 111.2, -110.0, ele + 50.0 * (index % 30) / 30.0, start_s + index * 20 + extra))
        if nap_at is not None and extra == 0 and done >= nap_at:
            extra = nap_s
            rows.append((lat0 - done / 111.2, -110.0, ele + 50.0 * (index % 30) / 30.0, start_s + index * 20 + extra))
    return rows


class RideFolderTests(unittest.TestCase):
    def folder(self, root: Path) -> Path:
        write_gpx(root / "td_day_1.gpx", leg(50.0, 40.0))
        two = leg(50.0 - 40.0 / 111.2, 70.0, start_s=86400, minutes=240, nap_at=30.0, nap_s=5400)
        write_gpx(root / "td_day_2.gpx", two)
        (root / "td_day_2_dup.gpx").write_bytes((root / "td_day_2.gpx").read_bytes())
        write_gpx(root / "td_day_4.gpx", leg(50.0 - 110.0 / 111.2, 30.0, start_s=3 * 86400))
        (root / "notes.txt").write_text("not a ride", encoding="utf-8")
        return root

    def test_a_copy_of_a_ride_file_is_left_out(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            rows = route_data.ride_files(self.folder(Path(folder)))
            self.assertEqual([(row["day"], row["path"].name) for row in rows], [(1, "td_day_1.gpx"), (2, "td_day_2.gpx"), (4, "td_day_4.gpx")])
            write_gpx(Path(folder) / "td_day_4b.gpx", leg(40.0, 5.0))
            with self.assertRaises(ValueError):
                route_data.ride_files(folder)

    def test_build_writes_the_shape_the_readers_expect(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            rides_dir = Path(folder) / "rides"
            rides_dir.mkdir()
            rides = self.folder(rides_dir)
            out = Path(folder) / "out"
            done = route_data.build(rides, out, base_picture=None, natural_earth=None)
            days = json.loads((out / "days.json").read_text(encoding="utf-8"))
            table = json.loads((out / "days_table.json").read_text(encoding="utf-8"))
            box = json.loads((out / "box.json").read_text(encoding="utf-8"))
            loaded_days, loaded_table = route_data.load_days(out)
        self.assertEqual(list(days), ["1", "2", "4"])
        self.assertTrue(all(isinstance(point, list) and len(point) == 2 for key in days for point in days[key]))
        self.assertAlmostEqual(days["1"][0][1], 50.0, places=3)
        self.assertEqual(days["1"][0][0], -110.0)
        self.assertEqual(sorted(box), ["east", "north", "south", "west"])
        self.assertEqual(done["days"], [[1], [2, 3], [4]])
        self.assertEqual(table["no_ride_file"], [])
        two = table["days"][1]
        self.assertEqual((two["file"], two["covers"]), ("td_day_2.gpx", [2, 3]))
        self.assertAlmostEqual(two["nights"][0]["km"], 30.0, delta=0.5)
        self.assertAlmostEqual(two["nights"][0]["stood_h"], 1.5, delta=0.05)
        self.assertLess(two["from_previous_m"], 50)
        for key in ("km", "miles", "elapsed", "climb_m", "climb_ft", "start_clock", "end_clock", "hours"):
            self.assertIn(key, two)
        self.assertEqual(table["days"][0]["start_clock"], "2026-06-12 06:00 MDT")
        third = route_data.day_points(loaded_days, loaded_table, 3)
        second = route_data.day_points(loaded_days, loaded_table, 2)
        cut = two["parts"]["3"]
        self.assertEqual(len(second["today"]), cut + 1)
        self.assertEqual(third["today"][0], days["2"][cut])
        self.assertEqual(len(third["ridden"]), len(days["1"]) + cut + 1)
        self.assertEqual(third["ahead"], days["4"])
        self.assertEqual(route_data.day_points(loaded_days, loaded_table, 1)["ridden"], [])
        with self.assertRaises(ValueError):
            route_data.day_points(loaded_days, loaded_table, 9)

    def test_the_route_box_matches_committed_asset(self) -> None:
        box = route_data.route_box()
        committed = json.loads((route_card.ROUTE_ASSETS / "box.json").read_text(encoding="utf-8"))
        for key in box:
            self.assertAlmostEqual(box[key], committed[key], places=9)

    def test_the_committed_route_has_every_day(self) -> None:
        days, table = route_data.load_days()
        self.assertEqual(sorted(days, key=int), [str(n) for n in (*range(1, 14), *range(15, 19))])
        covered = [day for row in table for day in row["covers"]]
        self.assertEqual(covered, list(range(1, 19)))
        self.assertEqual(next(row for row in table if row["day"] == 13)["file"], "td_day_13.fit")
        self.assertEqual(len(route_data.day_points(days, table, 2)["ridden"]), len(days["1"]))

    def test_borders_come_from_the_states_the_route_crosses(self) -> None:
        square = lambda west, south: [[[west, south], [west + 2, south], [west + 2, south + 2], [west, south + 2], [west, south]]]
        data = {
            "features": [
                {"properties": {"name": "Crossed"}, "geometry": {"type": "Polygon", "coordinates": square(-111.0, 48.0)}},
                {"properties": {"name": "Far"}, "geometry": {"type": "Polygon", "coordinates": square(-80.0, 30.0)}},
            ]
        }
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "ne.geojson"
            file.write_text(json.dumps(data), encoding="utf-8")
            borders = route_data.natural_earth_borders(file, [[-110.0, 49.5], [-110.0, 48.5]])
        self.assertEqual(borders["states"], ["Crossed"])
        self.assertEqual(borders["lines"][0][0], [48.0, -111.0])


class FiguresTests(unittest.TestCase):
    def test_missing_heights_are_filled_not_counted_as_climbing(self) -> None:
        self.assertEqual(route_card.fill_altitude([None, 0.0, 1000.0, None, 1010.0, 0, None]), [1000.0, 1000.0, 1000.0, 1005.0, 1010.0, 1010.0, 1010.0])
        self.assertEqual(route_card.fill_altitude([None, 0.0]), [0.0, 0.0])
        with tempfile.TemporaryDirectory() as folder:
            rows = [(50.0 - index * 0.0005, -110.0, None if index < 20 else 1000.0, index * 20) for index in range(200)]
            track = route_card.load_track(write_gpx(Path(folder) / "day.gpx", rows))
        self.assertEqual(track[0]["ele"], 1000.0)
        self.assertLess(float(route_card.climb_m([row["ele"] for row in track])[-1]), 1.0)

    def test_figures_command_prints_card_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            ride = write_gpx(Path(folder) / "td_day_2.gpx", leg(50.0, 40.0), export_time="2026-07-01T00:00:00Z")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                code = route_data.main(["figures", str(ride), "--day", "2", "--out", str(Path(folder) / "figures.json")])
            figures = json.loads(printed.getvalue())
            self.assertEqual(json.loads((Path(folder) / "figures.json").read_text(encoding="utf-8")), figures)
            track = route_card.load_track(ride)
        self.assertEqual(code, 0)
        self.assertEqual((figures["title"], figures["thumbnail"], figures["day"]), ("DAY TWO", "DAY 2", 2))
        shown = route_card.figures_at(track, figures["count_stops"]["km"])
        for key in ("km", "miles", "elapsed", "climb_m", "climb_ft"):
            self.assertEqual(figures[key], shown[key])
        self.assertAlmostEqual(figures["km"], 40.0, delta=0.11)
        self.assertEqual(figures["start"]["clock"], "2026-06-12 06:00 MDT")

    def test_cut_day_counts_to_arrival(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            ride = write_gpx(Path(folder) / "td_day_2.gpx", leg(50.0, 40.0, nap_at=29.3, nap_s=600))
            figures = route_data.figures(ride, to_km=30.0)
            track = route_card.load_track(ride)
        card = route_card.arrival(track, 30.0)
        self.assertEqual(figures["km"], route_card.figures_at(track, card["km"])["km"])
        self.assertAlmostEqual(figures["km"], 30.0, delta=0.11)
        self.assertIn("to km 30.0", figures["count_stops"]["why"])

    def test_trip_total_sums_earlier_days(self) -> None:
        table = [
            {"day": 1, "covers": [1], "miles": 156.9},
            {"day": 2, "covers": [2], "miles": 211.1},
            {"day": 3, "covers": [3, 4], "miles": 250.0, "file": "td_day_3.fit"},
            {"day": 5, "covers": [5], "miles": 100.0},
        ]
        self.assertEqual(route_data.trip_miles_before(1, table), 0.0)
        self.assertEqual(route_data.trip_miles_before(3, table), 368.0)
        self.assertEqual(route_data.trip_miles_before(5, table), 618.0)
        with self.assertRaises(ValueError):
            route_data.trip_miles_before(4, table)
        with self.assertRaises(ValueError):
            route_data.trip_miles_before(7, table)
        _days, committed = route_data.load_days()
        self.assertEqual(route_data.trip_miles_before(6, committed), 804.3)
        self.assertEqual(route_data.trip_miles_before(7, committed), 959.0)

    def test_days_table_separates_elapsed_and_moving_hours(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            rides = Path(folder) / "rides"
            rides.mkdir()
            write_gpx(rides / "td_day_1.gpx", leg(50.0, 40.0, nap_at=20.0, nap_s=3600))
            route_data.build(rides, Path(folder) / "out", base_picture=None, natural_earth=None)
            (row,) = json.loads((Path(folder) / "out" / "days_table.json").read_text(encoding="utf-8"))["days"]
        self.assertAlmostEqual(row["hours"] - row["moving_hours"], 1.0, delta=0.05)


class RouteCardTests(unittest.TestCase):
    def track(self):
        rows = [{"t": float(i), "lat": 51.0 - i * 0.0001, "lon": -115.0, "ele": 1400.0 + i, "km": i * 0.0111} for i in range(300)]
        junction = rows[-1]
        extra = [
            {"t": 300.0 + i, "lat": junction["lat"] - 0.00006 * min(i, 16 - i), "lon": -115.0, "ele": 1700.0, "km": junction["km"] + 0.0066 * i}
            for i in range(1, 17)
        ]
        tail = [
            {"t": 317.0 + i, "lat": junction["lat"], "lon": -115.0 + i * 0.0002, "ele": 1700.0, "km": extra[-1]["km"] + i * 0.014}
            for i in range(1, 60)
        ]
        return rows + extra + tail

    def clocked(self):
        rows = []
        for second in range(0, 7201, 10):
            stood = 240.0 if second > 3600 else 0.0
            km = 24.0 * second / 7200
            rows.append(
                {
                    "t": second + stood,
                    "lat": 49.5 - km / 111.2,
                    "lon": -115.0,
                    "ele": 1000.0 + 100.0 * min(1.0, max(0.0, km - 1.0)),
                    "km": km,
                    "unix": 1781349070.0 + second + stood,
                }
            )
        return rows

    def test_at_km_and_backtracks(self) -> None:
        self.assertAlmostEqual(route_card.at_km(self.track(), 1.11)["t"], 100.0, delta=0.5)
        found = route_card.backtracks(self.track())
        self.assertEqual(len(found), 1)
        self.assertGreater(found[0]["extra_m"], 40)

        first = self.track()
        last = first[-1]
        second = [{**row, "t": row["t"] + 7 * 3600.0, "km": row["km"] + last["km"] + 30.0, "lat": row["lat"] - 0.5} for row in first]
        both = route_card.backtracks(first + second)
        self.assertEqual(len(both), 2)
        self.assertGreater(both[1]["t"], 6 * 3600.0)

    def test_cli_guards(self) -> None:
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            code = route_card.main(["cards", "track.json"])
        self.assertEqual(code, 2)
        self.assertIn("end_card", said.getvalue())

        for command in (["stops", "day.fit"], ["facts", "day.FIT", "--km", "10"], ["places", "ride.gpx", "--km", "3"]):
            said = io.StringIO()
            with contextlib.redirect_stderr(said):
                code = route_card.main(command)
            self.assertEqual(code, 2)
            self.assertIn("is a ride file", said.getvalue())

    def test_km_facts_and_day_figures(self) -> None:
        track = self.clocked()
        climb = route_card.km_facts(track, 1.0)
        self.assertEqual((climb["minute"], climb["clock"], climb["elevation_m"]), (5, "05:16 MDT", 1000))
        self.assertAlmostEqual(climb["grade_pct"], 10.0, delta=0.2)
        self.assertFalse(climb["stopped"])
        stand = route_card.km_facts(track, 12.0)
        self.assertTrue(stand["stopped"])
        self.assertAlmostEqual(stand["stopped_s"], 240, delta=15)

        figures = route_card.day_figures(track)
        self.assertEqual((figures["km"], figures["miles"], figures["elapsed"], figures["moving"]), (24.0, 14.9, "2:04", "2:00"))
        self.assertEqual((figures["climb_m"], figures["climb_ft"]), (100, 330))

        part = route_card.cut_track(track, from_km=12.0)
        self.assertEqual((part[0]["km"], part[0]["t"]), (0.0, 0.0))
        self.assertAlmostEqual(part[-1]["km"], 12.0, places=6)

    def test_places_caching_and_offline_mode(self) -> None:
        track = self.track()
        here = route_card.at_km(track, 1.0)
        answers = [
            {"elements": [{"type": "node", "lat": 51.0, "lon": -115.0, "tags": {"name": "Start Town", "place": "town"}}]},
            {"elements": [{"type": "way", "tags": {"name": "River Trail", "highway": "path"}, "geometry": [{"lat": here["lat"] + 0.001, "lon": -115.0}, {"lat": here["lat"] - 0.001, "lon": -115.0}]}]},
            {"elements": []},
        ]
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(route_card, "_overpass", side_effect=answers) as asked:
                first = route_card.places_cached(track, [1.0], folder)
            self.assertEqual(asked.call_count, 3)
            self.assertEqual(first[0]["on"], "River Trail")
            with mock.patch.object(route_card, "_overpass", side_effect=AssertionError("asked the network again")):
                self.assertEqual(route_card.places_cached(track, [1.0], folder), first)
                self.assertEqual(route_card.places_cached(track, [2.0], folder, network=False)[0]["nearest_town"][:10], "Start Town")
                (Path(folder) / "places.json").write_text("", encoding="utf-8")
                self.assertEqual(route_card.places_cached(track, [1.0], folder, network=False), first)

    def test_basemap_offline_and_invalid_tile_rejection(self) -> None:
        west, east, south, north = 10.0, 10.2, 10.0, 10.1
        wanted, tiles = route_card.tiles_needed(west, east, south, north, 600)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(route_card, "TILE_FALLBACKS", ()), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("asked the network")):
            report: dict = {}
            self.assertIsNone(route_card.basemap(west, east, south, north, 600, folder, network=False, report=report))
            self.assertEqual(len(report["missing"]), len(tiles))
            lower = wanted - 2
            for x, y in route_card._tiles_of(west, east, south, north, lower):
                Image.new("RGB", (256, 256), (200, 150, 90)).save(Path(folder) / f"{lower}_{x}_{y}.png")
            report = {}
            picture = route_card.basemap(west, east, south, north, 600, folder, network=False, report=report)
            self.assertEqual((report["zoom_wanted"], report["zoom_used"]), (wanted, lower))
            self.assertEqual(picture.shape[2], 3)

        png = io.BytesIO()
        Image.new("RGB", (256, 256), (200, 150, 90)).save(png, "PNG")
        asked = []

        class Answer:
            def __init__(self, body):
                self.body = body
            def __enter__(self):
                return self
            def __exit__(self, *_):
                return False
            def read(self):
                return self.body

        def urlopen(request, timeout=0):
            asked.append(request.full_url)
            return Answer(b"<!DOCTYPE html><html>Human verification</html>" if len(asked) == 1 else png.getvalue())

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(route_card, "TILE_FALLBACKS", ()), \
                mock.patch("urllib.request.urlopen", side_effect=urlopen), mock.patch("time.sleep"):
            x, y = tiles[-1]
            (Path(folder) / f"{wanted}_{x}_{y}.png").write_bytes(b"<!DOCTYPE html><html>Human verification</html>")
            report = {}
            picture = route_card.basemap(west, east, south, north, 600, folder, report=report)
            kept = [path.read_bytes()[:4] for path in Path(folder).glob("*.png")]
        self.assertIsNotNone(picture)
        self.assertEqual((report["zoom_used"], report["missing"]), (wanted, []))
        self.assertTrue(all(head == b"\x89PNG" for head in kept))

    def test_tile_folder_env_var(self) -> None:
        with mock.patch.dict(os.environ, {"ROUTE_ANIMATION_TILES": "D:/somewhere/tiles"}):
            self.assertEqual(route_card.tile_folder(), Path("D:/somewhere/tiles"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ROUTE_ANIMATION_TILES", None)
            self.assertEqual(route_card.tile_folder().parts[-2:], ("data", "tiles"))


class StyleAndAudioBedTests(unittest.TestCase):
    def test_route_style_helpers(self) -> None:
        self.assertEqual(route_style.day_title(2), "DAY TWO")
        self.assertEqual(route_style.day_title(21), "DAY 21")
        self.assertEqual(route_style.stop_title("Eureka"), "EUREKA")
        self.assertEqual(route_style.stop_title(None), "RESUPPLY")
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "day2_end.mp4"
            self.assertEqual(route_style.next_free(base), base)
            base.write_bytes(b"x")
            second = route_style.next_free(base)
            self.assertEqual(second.name, "day2_end_b.mp4")
            second.write_bytes(b"x")
            self.assertEqual(route_style.next_free(second).name, "day2_end_c.mp4")

    def test_default_audio_bed_levels_and_peaks(self) -> None:
        self.assertTrue(audio_bed.DEFAULT_BED.is_file())
        with tempfile.TemporaryDirectory() as folder:
            out = audio_bed.bed(3.0, Path(folder) / "bed.wav")
            samples = audio_bed.decode(out)
        self.assertAlmostEqual(audio_bed.lufs(samples[: audio_bed.SAMPLE_RATE * 3]), -34.0, delta=2.0)
        self.assertLessEqual(audio_bed.peak_db(samples), -13.5)


if __name__ == "__main__":
    unittest.main()
