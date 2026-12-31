"""The opening map of a later day: its names, its card clear of the route, its length, its sound.

Rendered small (480x270) on a flat page with no tiles, so nothing touches the network.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from route_animation import day_map, route_card, route_style
from route_animation.audio_bed import decode, lufs
from route_animation.style_constants import DAY_MAP_MAX_S, NO_SOUND_LUFS

SMALL = (480, 270)
LABELS = {"route": {"start": "TOP TOWN", "finish": "LAST TOWN"}, "regions": [{"name": "A STATE", "lat": 9.0, "lon": 12.0}],
          "days": {"1": {"start": "TOP TOWN", "end": "MID TOWN"}, "2": {"end": "LOW TOWN"}}}


def assets(folder: Path) -> Path:
    """A three-day route down the right of a frame that spans 20 degrees."""
    def leg(lat0, lat1):
        return [[round(13.0 + 0.3 * np.sin(lat), 4), round(float(lat), 4)] for lat in np.linspace(lat0, lat1, 40)]

    (folder / "days.json").write_text(json.dumps({"1": leg(11.5, 10.5), "2": leg(10.5, 9.5), "3": leg(9.5, 8.0)}), encoding="utf-8")
    (folder / "box.json").write_text(json.dumps({"west": 0.0, "east": 20.0, "south": 7.0, "north": 12.5}), encoding="utf-8")
    return folder


class NameTests(unittest.TestCase):
    def test_a_day_starts_where_the_day_before_ended(self):
        self.assertEqual(day_map.day_labels(LABELS, 2), ("MID TOWN", "LOW TOWN"))
        self.assertEqual(day_map.day_labels(LABELS, 1), ("TOP TOWN", "MID TOWN"))
        self.assertEqual(day_map.day_labels(LABELS, 3), ("LOW TOWN", ""))            # the end is not known yet: no name
        self.assertEqual(day_map.day_labels(LABELS, 5), ("", ""))
        self.assertEqual(day_map.day_labels(LABELS, 3, start="A", end="B"), ("A", "B"))

    def test_the_committed_names_cover_day_two(self):
        labels = json.loads(day_map.LABELS.read_text(encoding="utf-8"))
        self.assertEqual(day_map.day_labels(labels, 2), ("FERNIE, BRITISH COLUMBIA", "WHITEFISH, MONTANA"))
        self.assertNotIn("BANFF", Path(day_map.__file__).read_text(encoding="utf-8"))  # the names are data, not code

    def test_the_close_up_holds_the_whole_stretch(self):
        points = [[-115.06, 49.51], [-114.9, 48.9], [-114.34, 48.40]]
        west, east, south, north = day_map.inset_window(points, 1400 / 1160)
        self.assertTrue(west < -115.06 and east > -114.34 and south < 48.40 and north > 49.51)

    def test_the_card_may_not_cover_the_route(self):
        x, _y, w, _ = day_map.card_box(2125.0, 3840)
        self.assertLess(x + w, 2125 - day_map.ROUTE_GAP)
        with self.assertRaises(RuntimeError):
            day_map.card_box(1500.0, 3840)


class RenderTests(unittest.TestCase):
    def render(self, folder: Path, **more):
        report = {}
        with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
            path = day_map.render_day_map(more.pop("day", 2), more.pop("target", folder / "td2_map.mp4"), assets=assets(folder), base_picture=folder / "none.png",
                                          labels=LABELS, size=SMALL, tiles=folder / "tiles", network=False, plain=more.pop("plain", True), report=report, **more)
        return path, report

    def test_a_still_names_the_day_and_draws_the_days_ridden_in_blue(self):
        import cv2

        with tempfile.TemporaryDirectory() as folder:
            start, _ = self.render(Path(folder), still=0.0, still_path=Path(folder) / "a.png")
            first = cv2.imread(str(start))
            end, report = self.render(Path(folder), still=1.0, still_path=Path(folder) / "b.png")
            last = cv2.imread(str(end))
        self.assertEqual((report["title"], report["start"], report["end"]), ("DAY TWO", "MID TOWN", "LOW TOWN"))
        self.assertEqual(last.shape, (270, 480, 3))
        blue = np.array(route_style.bgr(route_style.BLUE))

        def blues(frame):
            return int((np.abs(frame.astype(int) - blue).sum(axis=2) < 60).sum())

        self.assertGreater(blues(first), 20)                 # day one is blue from the first frame
        self.assertGreater(blues(last), blues(first) + 40)   # and today's stretch has drawn in by the last
        x, _y, w, _h = report["card"]
        self.assertLess(x + w, report["route_left_px"])      # the card is clear of the route

    def test_a_map_is_at_most_six_seconds(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                self.render(Path(folder), seconds=DAY_MAP_MAX_S + 0.5)

    def test_a_close_up_with_no_tiles_is_an_error_unless_plain(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "none.png").write_bytes(b"")     # so the whole-route picture is "there" but the tiles are not
            import cv2

            cv2.imwrite(str(Path(folder) / "none.png"), np.full((27, 48, 3), 200, dtype=np.uint8))
            with self.assertRaises(RuntimeError) as caught:
                self.render(Path(folder), still=1.0, still_path=Path(folder) / "a.png", plain=False)
        self.assertIn("--plain", str(caught.exception))

    def test_the_clip_has_sound_and_is_never_written_over(self):
        with tempfile.TemporaryDirectory() as folder:
            first, report = self.render(Path(folder), seconds=0.6)
            second, _ = self.render(Path(folder), seconds=0.6)
            data = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(first)], capture_output=True, check=True).stdout)
            sound = decode(first)
        self.assertEqual((first.name, second.name), ("td2_map.mp4", "td2_map_b.mp4"))
        kinds = {stream["codec_type"]: stream for stream in data["streams"]}
        self.assertEqual((kinds["video"]["width"], kinds["video"]["height"], kinds["video"]["r_frame_rate"]), (480, 270, "30000/1001"))
        self.assertLessEqual(float(kinds["video"]["duration"]), 0.6 + 1e-3)
        self.assertLessEqual(report["seconds"], 0.6)
        self.assertGreater(lufs(sound), NO_SOUND_LUFS)

    def test_a_day_inside_another_days_file_is_its_second_part(self):
        with tempfile.TemporaryDirectory() as folder:
            root = assets(Path(folder))
            (root / "days_table.json").write_text(json.dumps({"days": [{"day": 1, "covers": [1]}, {"day": 2, "covers": [2, 3], "parts": {"3": 25}}, {"day": 3 + 1, "covers": [4]}]}),
                                                  encoding="utf-8")
            days = json.loads((root / "days.json").read_text(encoding="utf-8"))
            days["4"] = days.pop("3")
            (root / "days.json").write_text(json.dumps(days), encoding="utf-8")
            report = {}
            with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
                day_map.render_day_map(3, root / "x.mp4", assets=root, base_picture=root / "none.png", labels=LABELS, size=SMALL, tiles=root / "tiles", network=False,
                                       plain=True, still=1.0, still_path=root / "a.png", report=report)
        self.assertEqual(report["today_points"], 15)          # points 25 to 39 of the shared file
        self.assertEqual(report["ridden_points"], 40 + 26)


if __name__ == "__main__":
    unittest.main()


class PositionMapTests(unittest.TestCase):
    """The opening map Patrick asked for on TD-2 v1.4: the whole route, his dot, the ride's start clock, a zoom in."""

    def test_the_clock_reads_as_a_time_and_a_date(self):
        self.assertEqual(day_map.clock_words("2026-06-13 05:11 MDT"), ("5:11 AM", "SATURDAY, JUNE 13"))
        self.assertEqual(day_map.clock_words("2026-06-14 13:05 MDT"), ("1:05 PM", "SUNDAY, JUNE 14"))

    def test_the_zoom_starts_on_the_whole_box_and_ends_close_on_the_dot(self):
        box = {"west": -146.0, "east": -91.0, "south": 29.6, "north": 52.9}
        at = (-115.06, 49.51)
        start = day_map.zoom_window(0.0, 6.0, box, at, 16 / 9)
        for got, want in zip(start, (box["west"], box["east"], box["south"], box["north"])):
            self.assertAlmostEqual(got, want, places=6)
        west, east, south, north = day_map.zoom_window(5.9, 6.0, box, at, 16 / 9)
        self.assertAlmostEqual((west + east) / 2, at[0], places=6)
        self.assertAlmostEqual((south + north) / 2, at[1], places=6)
        self.assertAlmostEqual(north - south, day_map.POS_FINAL_LAT, places=6)
        import math

        self.assertAlmostEqual((east - west) * math.cos(math.radians(at[1])) / (north - south), 16 / 9, places=4)  # true shape at the dot

    def test_a_plain_still_has_the_card_and_his_dot_and_says_which_map_it_is(self):
        import cv2

        with tempfile.TemporaryDirectory() as folder:
            root = assets(Path(folder))
            report = {}
            with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
                still = day_map.render_position_map(2, root / "m.mp4", clock="2026-06-13 05:11 MDT", assets=root, base_picture=root / "none.png", labels=LABELS,
                                                    size=SMALL, tiles=root / "tiles", network=False, plain=True, still=1.0, still_path=root / "end.png", report=report)
            frame = cv2.imread(str(still))
        self.assertEqual((report["style"], report["clock"], report["date"], report["place"]), ("position", "5:11 AM", "SATURDAY, JUNE 13", "MID TOWN"))
        blue = np.array(route_style.bgr(route_style.BLUE))
        h, w = frame.shape[:2]
        middle = frame[h // 2 - 12 : h // 2 + 12, w // 2 - 12 : w // 2 + 12].astype(int)
        self.assertTrue((np.abs(middle - blue).sum(axis=2) < 60).any())   # his dot is in the middle at the end of the zoom
        x, y, cw, ch = report["card"]
        page = np.array(route_style.bgr(route_style.PAGE))
        self.assertTrue((np.abs(frame[y + ch - 4, x + 10 : x + cw - 10].astype(int) - page).sum(axis=1) < 40).mean() > 0.8)  # the card is drawn

    def test_the_card_carries_the_trip_total_under_a_second_rule(self):
        # His note of 2026-12-09: "For all future videos include total milage for the trip at the start and end animation".
        made = {}
        with tempfile.TemporaryDirectory() as folder:
            root = assets(Path(folder))
            for name, miles in (("with", 1152.4), ("without", None)):
                report = {}
                with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
                    day_map.render_position_map(2, root / "m.mp4", clock="2026-06-13 05:11 MDT", trip_before_mi=miles, assets=root, base_picture=root / "none.png",
                                                labels=LABELS, size=SMALL, tiles=root / "tiles", network=False, plain=True, still=1.0,
                                                still_path=root / f"{name}.png", report=report)
                made[name] = report
        self.assertEqual(made["with"]["trip"], {"before_mi": 1152.4, "card_reads": ["1,152.4 MILES", "TRIP TOTAL"]})
        self.assertIsNone(made["without"]["trip"])
        self.assertGreater(made["with"]["card"][3], made["without"]["card"][3])      # the card is taller by the trip's rows
        self.assertEqual(made["with"]["card"][:2], made["without"]["card"][:2])

    def test_the_command_sums_the_earlier_days_unless_told_not_to(self):
        import contextlib
        import io

        got = []
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(day_map, "render_position_map", side_effect=lambda *a, **k: got.append(k.get("trip_before_mi"))), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            argv = ["--clock", "2026-06-17 05:55 MDT", "--out", str(Path(folder) / "m.mp4")]
            day_map.main(["--day", "6", *argv])                                      # the committed table: 804.3 miles before Day Six
            day_map.main(["--day", "6", *argv, "--no-trip-total"])
            day_map.main(["--day", "6", *argv, "--trip-before", "800"])
            with self.assertRaises(SystemExit):                                      # day 14 is inside day 13's file: said, not left off
                day_map.main(["--day", "14", *argv])
        self.assertEqual(got, [804.3, None, 800.0])

    def test_the_clip_writes_a_report_beside_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = assets(Path(folder))
            with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
                clip = day_map.render_position_map(2, root / "m.mp4", clock="2026-06-13 05:11 MDT", assets=root, base_picture=root / "none.png", labels=LABELS,
                                                   size=SMALL, tiles=root / "tiles", network=False, plain=True, seconds=0.5)
            made = json.loads(clip.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(made["style"], "position")
