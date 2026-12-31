"""A detour's map: the loop found on the track, the view that holds it, the clip's clock, the names' places.

Rendered small (480x270) on a flat page with no tiles, so nothing touches the network.
"""

import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from route_animation import detour_map, route_card, route_style
from route_animation.audio_bed import decode, lufs
from route_animation.style_constants import NO_SOUND_LUFS

SMALL = (480, 270)
START_UNIX = 1781980800.0   # 2026-06-20 18:40:00 UTC, 12:40 on his clock
STEP_M = 5.0


def track(legs, *, stand_at=None, stand_rows=0):
    """A track of one row a second at 5 m/s along legs of (east m, north m), from 42 N 108 W. ``stand_at`` is a row he
    stands at for ``stand_rows`` rows."""
    spots = [(0.0, 0.0)]
    for east, north in legs:
        count = int(round(math.hypot(east, north) / STEP_M))
        x0, y0 = spots[-1]
        spots += [(x0 + east * i / count, y0 + north * i / count) for i in range(1, count + 1)]
    rows, km = [], 0.0
    for index, (x, y) in enumerate(spots):
        if index:
            km += math.hypot(x - spots[index - 1][0], y - spots[index - 1][1]) / 1000.0
        for _ in range(1 + (stand_rows if index == stand_at else 0)):
            rows.append({"t": float(len(rows)), "lat": 42.0 + y / 111200.0, "lon": -108.0 + x / (111200.0 * math.cos(math.radians(42.0))), "ele": 2000.0,
                         "km": round(km, 5), "unix": START_UNIX + len(rows), "speed": 5.0})
    return rows


# East along the route for 1.5 km, a 1.2 km square off it and back to the same point, then south on the route.
ROUTE_IN, LOOP, ROUTE_OUT = [(1500, 0)], [(0, 300), (300, 0), (0, -300), (-300, 0)], [(0, -1500)]
LEFT, BACK = 300, 540   # the rows of the point: 1500 m and 2700 m in, 5 m a row


class FinderTests(unittest.TestCase):
    def test_a_loop_is_found_by_its_two_ends(self):
        found = detour_map.detours(track(ROUTE_IN + LOOP + ROUTE_OUT))
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["left"], LEFT, delta=3)     # within the 12 m that counts as the same place
        self.assertAlmostEqual(found[0]["back"], BACK, delta=3)
        self.assertAlmostEqual(found[0]["km"], 1.2, delta=0.03)
        self.assertEqual(detour_map.find_detour(track(ROUTE_IN + LOOP + ROUTE_OUT)), found[0])

    def test_a_ride_that_never_comes_back_has_none(self):
        self.assertEqual(detour_map.detours(track(ROUTE_IN + ROUTE_OUT)), [])
        self.assertIsNone(detour_map.find_detour(track(ROUTE_IN + ROUTE_OUT)))
        self.assertEqual(detour_map.detours([]), [])

    def test_a_short_turn_round_is_not_a_detour(self):
        short = [(0, 100), (100, 0), (0, -100), (-100, 0)]             # 400 m: a missed turn, `route_card.backtracks`
        self.assertEqual(detour_map.detours(track(ROUTE_IN + short + ROUTE_OUT)), [])
        self.assertEqual(len(detour_map.detours(track(ROUTE_IN + short + ROUTE_OUT), rode_km=0.3)), 1)

    def test_standing_an_hour_is_neither_a_detour_nor_a_slow_search(self):
        rows = track(ROUTE_IN + LOOP + ROUTE_OUT, stand_at=100, stand_rows=3600)
        found = detour_map.detours(rows)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["left"], LEFT + 3600, delta=3)

    def test_the_longest_of_two_loops_is_the_days_detour(self):
        small = [(0, 250), (250, 0), (0, -250), (-250, 0)]
        rows = track(ROUTE_IN + small + [(0, -1500)] + [(-400, 0), (0, -400), (400, 0), (0, 400)] + [(1500, 0)])
        found = detour_map.detours(rows)
        self.assertEqual([round(loop["km"], 1) for loop in found], [1.0, 1.6])
        self.assertEqual(detour_map.find_detour(rows), found[1])

    def test_the_facts_are_the_clocks_the_miles_and_the_minutes(self):
        rows = track(ROUTE_IN + LOOP + ROUTE_OUT)
        facts = detour_map.detour_facts(rows, LEFT, BACK)
        self.assertEqual((facts["left_clock"], facts["back_clock"]), ("12:45", "12:49"))    # 300 s and 540 s after 12:40
        self.assertEqual(detour_map.detour_facts(rows, LEFT, BACK, utc_offset_h=-7)["left_clock"], "11:45")
        self.assertAlmostEqual(facts["km"], 1.2, places=3)
        self.assertEqual(facts["card_reads"], ["0.7 MILES", "4 MIN"])
        self.assertEqual(facts["ends_apart_m"], 0.0)
        self.assertEqual(facts["far_row"], LEFT + 120)                                      # the far corner of the square
        with self.assertRaises(ValueError):
            detour_map.detour_facts(rows, BACK, LEFT)

    def test_the_card_reads_as_he_would_say_it(self):
        self.assertEqual((detour_map.miles_words(3.948), detour_map.minutes_words(1486)), ("2.5 MILES", "25 MIN"))
        self.assertEqual((detour_map.miles_words(0.0), detour_map.minutes_words(0)), ("0.0 MILES", "0 MIN"))


class ViewTests(unittest.TestCase):
    POINTS = [[-108.10, 42.19], [-108.085, 42.194], [-108.085, 42.187], [-108.098, 42.186]]

    def shares(self, view, points=None):
        rows = np.array(points or self.POINTS)
        return (rows[:, 0] - view[0]) / (view[1] - view[0]), (view[3] - rows[:, 1]) / (view[3] - view[2])

    def test_the_view_holds_every_point_clear_of_the_edge_in_true_shape(self):
        view = detour_map.view_box(self.POINTS, 16 / 9)
        x, y = self.shares(view)
        pad = detour_map.PAD
        self.assertTrue((x >= pad - 1e-9).all() and (x <= 1 - pad + 1e-9).all() and (y >= pad - 1e-9).all() and (y <= 1 - pad + 1e-9).all())
        self.assertTrue(math.isclose(x.min(), pad, abs_tol=1e-6) or math.isclose(y.min(), pad, abs_tol=1e-6))   # as close as the pad lets it be
        squeeze = math.cos(math.radians((view[2] + view[3]) / 2))
        self.assertAlmostEqual((view[1] - view[0]) * squeeze / (view[3] - view[2]), 16 / 9, places=3)

    def test_no_point_falls_under_the_card(self):
        card = (0.32, 0.45)
        points = self.POINTS + [[-108.10, 42.1935]]         # the route comes in from the top left, where the card is
        whole = detour_map.view_box(points, 16 / 9)
        x, y = self.shares(whole, points)
        self.assertTrue(((x < card[0]) & (y < card[1])).any())
        view = detour_map.view_box(points, 16 / 9, keep_out=card)
        x, y = self.shares(view, points)
        self.assertFalse(((x < card[0] - 1e-9) & (y < card[1] - 1e-9)).any())
        self.assertTrue((x <= 1 - detour_map.PAD + 1e-9).all() and (y >= detour_map.PAD - 1e-9).all() and (y <= 1 - detour_map.PAD + 1e-9).all())
        self.assertGreater(view[3] - view[2], whole[3] - whole[2])   # a wider view, to make the room

    def test_points_that_miss_the_card_keep_the_whole_frame(self):
        low = [[-108.10, 42.186], [-108.085, 42.1861]]      # a flat line: it sits mid-frame, under no card in the corner
        self.assertEqual(detour_map.view_box(low, 16 / 9, keep_out=(0.32, 0.45)), detour_map.view_box(low, 16 / 9))

    def test_a_tall_loop_goes_beside_the_card_and_a_wide_one_may_go_below(self):
        tall = [[-108.10, 42.19], [-108.099, 42.21]]
        x, y = self.shares(detour_map.view_box(tall, 16 / 9, keep_out=(0.32, 0.45)), tall)
        self.assertTrue((x >= 0.32 - 1e-9).all())
        wide = [[-108.10, 42.19], [-108.00, 42.191], [-108.10, 42.192]]
        x, y = self.shares(detour_map.view_box(wide, 16 / 9, keep_out=(0.6, 0.3)), wide)
        self.assertTrue((y >= 0.3 - 1e-9).all())

    def test_the_push_in_keeps_the_centre(self):
        view = (-108.1, -108.0, 42.1, 42.2)
        closer = detour_map.pushed(view, 1.25)
        self.assertAlmostEqual(closer[1] - closer[0], 0.08)
        self.assertAlmostEqual((closer[0] + closer[1]) / 2, -108.05)
        self.assertAlmostEqual((closer[2] + closer[3]) / 2, 42.15)


class ClockTests(unittest.TestCase):
    def test_the_dot_leaves_at_point_six_and_is_back_one_point_six_before_the_end(self):
        self.assertEqual(detour_map.progress(0.0, 9.0), (0.0, 0.0))
        self.assertEqual(detour_map.progress(detour_map.DRAW_FROM_S, 9.0), (0.0, 0.0))
        off, on = detour_map.progress(9.0 - detour_map.BACK_S, 9.0)
        self.assertAlmostEqual(off, 1.0)
        self.assertEqual(on, 0.0)
        self.assertEqual(detour_map.progress(9.0, 9.0), (1.0, 1.0))

    def test_the_detour_is_ridden_evenly(self):
        middle = (detour_map.DRAW_FROM_S + 9.0 - detour_map.BACK_S) / 2
        self.assertAlmostEqual(detour_map.progress(middle, 9.0)[0], 0.5)
        steps = [detour_map.progress(t, 9.0)[0] for t in np.linspace(detour_map.DRAW_FROM_S, 9.0 - detour_map.BACK_S, 11)]
        self.assertTrue(np.allclose(np.diff(steps), 0.1))

    def test_the_way_on_slows_but_never_stops_before_the_end(self):
        shares = [detour_map.progress(t, 6.0)[1] for t in np.linspace(6.0 - detour_map.BACK_S, 6.0, 9)]
        self.assertTrue((np.diff(shares) > 0).all())
        self.assertTrue((np.diff(np.diff(shares)) < 0).all())


class NameTests(unittest.TestCase):
    def test_a_name_goes_on_its_preferred_side_when_that_is_free(self):
        grid = np.zeros((60, 100), dtype=bool)
        x, y = detour_map.label_spot((20, 5), (50, 30), grid, prefer=(-1, -1), gap=4)
        self.assertTrue(x + 20 <= 50 and y + 5 <= 30)                  # left of the point and above it
        x, y = detour_map.label_spot((20, 5), (50, 30), grid, prefer=(1, 1), gap=4)
        self.assertTrue(x >= 50 and y >= 30)

    def test_a_name_keeps_off_what_is_blocked_and_clear_of_the_point(self):
        grid = np.zeros((60, 100), dtype=bool)
        grid[:30, :50] = True                                           # all of above left is taken
        x, y = detour_map.label_spot((20, 5), (50, 30), grid, prefer=(-1, -1), gap=4)
        self.assertFalse(grid[y : y + 5, x : x + 20].any())
        nearest = math.hypot(max(x - 50, 0, 50 - (x + 20)), max(y - 30, 0, 30 - (y + 5)))
        self.assertGreaterEqual(nearest, 4)
        self.assertLess(nearest, 8)                                     # and no farther than it has to be

    def test_no_free_place_is_none(self):
        self.assertIsNone(detour_map.label_spot((20, 5), (50, 30), np.ones((60, 100), dtype=bool)))
        self.assertIsNone(detour_map.label_spot((200, 5), (50, 30), np.zeros((60, 100), dtype=bool)))


class RenderTests(unittest.TestCase):
    ROWS = track(ROUTE_IN + LOOP + ROUTE_OUT)

    def render(self, folder: Path, **more):
        report = {}
        with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
            path = detour_map.render_detour_map(self.ROWS, more.pop("target", folder / "detour.mp4"), size=SMALL, tiles=folder / "tiles", network=False,
                                                plain=more.pop("plain", True), report=report, **more)
        return path, report

    def test_the_detour_draws_in_orange_and_the_names_and_the_count_are_right(self):
        import cv2

        orange = np.array(route_style.bgr(route_style.ORANGE))

        def oranges(frame):
            return int((np.abs(frame[:, 150:].astype(int) - orange).sum(axis=2) < 60).sum())   # right of the card, whose minutes are orange too

        with tempfile.TemporaryDirectory() as folder:
            frames = []
            for share in (0.0, 0.4, 1.0):
                path, report = self.render(Path(folder), still=share, still_path=Path(folder) / f"{share}.png")
                frames.append(cv2.imread(str(path)))
        self.assertEqual(frames[0].shape, (270, 480, 3))
        self.assertEqual(oranges(frames[0]), 0)                         # he has not left yet
        self.assertGreater(oranges(frames[1]), 40)
        self.assertGreater(oranges(frames[2]), oranges(frames[1]) + 40)
        self.assertAlmostEqual(report["left_row"], LEFT, delta=3)
        self.assertEqual(report["names"], [f"LEFT THE ROUTE {report['left_clock']}", f"BACK AT THE SAME POINT {report['back_clock']}"])
        self.assertEqual((report["left_clock"], report["back_clock"]), ("12:44", "12:49"))
        self.assertEqual(report["card_reads"], ["0.8 MILES", "4 MIN"])
        self.assertEqual(report["map"], "plain")
        self.assertEqual(route_card.MAX_ZOOM, 15)                       # the close map's zoom is put back

    def test_the_rows_given_by_hand_are_the_ones_drawn(self):
        with tempfile.TemporaryDirectory() as folder:
            _, report = self.render(Path(folder), left=LEFT, back=BACK, still=1.0, still_path=Path(folder) / "a.png")
            with self.assertRaises(ValueError):
                self.render(Path(folder), left=LEFT, still=1.0, still_path=Path(folder) / "b.png")
        self.assertEqual((report["left_row"], report["back_row"], report["card_reads"]), (LEFT, BACK, ["0.7 MILES", "4 MIN"]))

    def test_the_two_names_overlap_neither_each_other_nor_the_card(self):
        with tempfile.TemporaryDirectory() as folder:
            _, report = self.render(Path(folder), still=1.0, still_path=Path(folder) / "a.png")
        k = SMALL[0] / 3840.0
        sizes = [detour_map.text_patch(words, round(report["name_px"] * k))[1].shape[:2] for words in report["names"]]
        (ax, ay), (bx, by) = report["names_at"]
        (ah, aw), (bh, bw) = sizes
        self.assertTrue(ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)

    def test_a_map_is_six_to_twelve_seconds_and_needs_tiles_unless_plain(self):
        with tempfile.TemporaryDirectory() as folder:
            for seconds in (5.0, 12.5):
                with self.assertRaises(ValueError):
                    self.render(Path(folder), seconds=seconds)
            with self.assertRaises(RuntimeError) as caught:
                self.render(Path(folder), still=1.0, still_path=Path(folder) / "a.png", plain=False)
            self.assertIn("--plain", str(caught.exception))
            with self.assertRaises(RuntimeError) as caught:
                with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
                    detour_map.render_detour_map(track(ROUTE_IN + ROUTE_OUT), Path(folder) / "x.mp4", size=SMALL, tiles=Path(folder) / "tiles", network=False, plain=True)
            self.assertIn("--from-row", str(caught.exception))

    def test_the_clip_has_sound_a_report_beside_it_and_is_never_written_over(self):
        with tempfile.TemporaryDirectory() as folder:
            first, report = self.render(Path(folder), seconds=6.0)
            second, _ = self.render(Path(folder), seconds=6.0)
            data = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(first)], capture_output=True, check=True).stdout)
            sound = decode(first)
            beside = json.loads(first.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual((first.name, second.name), ("detour.mp4", "detour_b.mp4"))
        kinds = {stream["codec_type"]: stream for stream in data["streams"]}
        self.assertEqual((kinds["video"]["width"], kinds["video"]["height"], kinds["video"]["r_frame_rate"]), (480, 270, "30000/1001"))
        self.assertEqual(int(kinds["video"]["nb_read_frames"]), report["frames"])
        self.assertEqual(report["frames"], 179)                         # whole frames, never over six seconds
        self.assertEqual(report["label_end"], 5.972)
        self.assertEqual((beside["label_end"], beside["style"]), (report["label_end"], "detour"))
        self.assertGreater(lufs(sound), NO_SOUND_LUFS)


if __name__ == "__main__":
    unittest.main()
