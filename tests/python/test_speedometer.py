"""Unit tests for the transparent speedometer overlay and ride speed detection."""

from __future__ import annotations

import datetime
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from route_animation import speedometer as sp
from route_animation import style_constants as N
from route_animation.route_style import INK, PAGE, rgb

KM_PER_MI = 1.609344
START_UNIX = 1781340000.0


def synthetic_track(gap: bool = True) -> list[dict[str, float]]:
    """1 s rows, 20 mph base, 40 mph for 200-205 (5 s run), 50 mph for 400-401 (2 s), and 40 mph split by a gap at 300-320."""
    rows, km = [], 0.0
    for t in range(0, 700):
        if gap and 300 < t < 320:
            continue
        mph = 20.0
        if 200 <= t <= 205:
            mph = 40.0
        elif 400 <= t <= 401:
            mph = 50.0
        elif 297 <= t <= 299 or 320 <= t <= 322:
            mph = 40.0
        rows.append({
            "t": float(t),
            "lat": 50.0 + t * 1e-5,
            "lon": -115.0,
            "ele": 1000.0,
            "km": km,
            "unix": START_UNIX + t,
            "speed": mph / 2.2369362920544,
        })
        km += mph * KM_PER_MI / 3600.0
    return rows


class FastRunsTests(unittest.TestCase):
    def test_five_second_run_counts_while_short_and_gap_split_do_not(self) -> None:
        runs = sp.fast_runs(synthetic_track())
        self.assertEqual(len(runs), 1)
        self.assertAlmostEqual(runs[0]["start"], 200.0, places=1)
        self.assertAlmostEqual(runs[0]["end"], 205.0, places=1)
        self.assertAlmostEqual(runs[0]["peak_mph"], 40.0, places=1)

    def test_device_speed_takes_precedence_over_distance_gradient(self) -> None:
        track = synthetic_track()
        for row in track:
            row["speed"] = 0.0
        self.assertEqual(sp.fast_runs(track), [])
        for row in track:
            row.pop("speed")
        self.assertEqual(len(sp.fast_runs(track)), 1)

    def test_gap_reads_as_nan(self) -> None:
        speed = sp.Speed(synthetic_track())
        self.assertTrue(np.isnan(speed.at([310.0])[0]))
        self.assertAlmostEqual(float(speed.at([202.5])[0]), 40.0, places=3)

    def test_gauge_top_rounds_up_to_next_ten(self) -> None:
        self.assertEqual(sp.gauge_top(43.2), 50.0)
        self.assertEqual(sp.gauge_top(50.0), 60.0)
        self.assertEqual(sp.gauge_top(20.0), 50.0)


class ClockAndKmTests(unittest.TestCase):
    def test_multi_day_clock_parsing_and_duplicate_detection(self) -> None:
        start = datetime.datetime(2026, 6, 24, 8, 15, tzinfo=datetime.timezone.utc).timestamp()
        track = [{"t": float(t), "km": t / 400.0, "speed": 2.5, "unix": start + t, "lat": 0.0, "lon": 0.0, "ele": 0.0} for t in range(0, 139800, 60)]
        first = (13 - 8) * 3600 + 18 * 60 + 43
        second = (13 - 8 + 24) * 3600 + 18 * 60 + 43
        self.assertAlmostEqual(sp.t_at_clock(track, "13:33:43", 0.0), first)
        self.assertAlmostEqual(sp.t_at_clock(track, "06-25 13:33:43", 0.0), second)
        self.assertAlmostEqual(sp.t_at_clock(track, "2026-06-25 13:33", 0.0), second - 43)
        self.assertTrue(sp.clock_twice(track, "13:33:43", 0.0))
        self.assertFalse(sp.clock_twice(track, "06-25 13:33:43", 0.0))
        with self.assertRaises(ValueError):
            sp.t_at_clock(track, "June 25 13:33", 0.0)

    def test_km_span_detects_stop_gap(self) -> None:
        track = [{"t": float(i), "km": i * 0.01, "lat": 0.0, "lon": 0.0, "ele": 0.0, "unix": 1e9 + i} for i in range(51)]
        track += [{"t": 110.0 + i, "km": 0.5 + i * 0.01, "lat": 0.0, "lon": 0.0, "ele": 0.0, "unix": 1e9 + 110 + i} for i in range(1, 50)]
        self.assertEqual(sp.km_span(track, 0.5), (50.0, 111.0))


class PictureTests(unittest.TestCase):
    def test_overlay_is_prores_4444_with_alpha_and_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            values = [36.0, 38.0, 40.0, 41.0, 39.0, 37.0]
            target = Path(folder) / sp.overlay_name(values, 50.0)
            made = sp.render_overlay(values, target, 50.0, size=(384, 216))
            probe = json.loads(
                subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,profile,pix_fmt,nb_frames,width", "-of", "json", str(made)],
                    capture_output=True,
                    text=True,
                ).stdout
            )["streams"][0]
            self.assertEqual((probe["codec_name"], probe["width"], int(probe["nb_frames"])), ("prores", 384, 6))
            self.assertTrue(probe["pix_fmt"].startswith("yuva"))
            stamp = made.stat().st_mtime_ns
            sp.render_overlay(values, target, 50.0, size=(384, 216))
            self.assertEqual(made.stat().st_mtime_ns, stamp)

    def test_gauge_has_transparent_background_and_outline(self) -> None:
        gauge = sp.Gauge(50.0)
        frame = np.asarray(gauge.frame(44.0))
        ox, oy = gauge.origin
        card_w, card_h = N.SPEEDO_CARD_PX
        box = frame[oy : oy + card_h, ox : ox + card_w]
        for y, x in ((12, 12), (12, card_w - 12), (card_h - 12, 12), (card_h - 12, card_w - 12), (int(N.SPEEDO_ARC_CENTER_PX) - 150, card_w // 2)):
            self.assertEqual(int(box[y, x, 3]), 0, (y, x))
        self.assertLess(float((box[..., 3] > 0).mean()), 0.40)
        opaque = box[box[..., 3] == 255][:, :3]
        colors = {tuple(int(v) for v in row) for row in opaque[:: max(1, len(opaque) // 4000)]}
        self.assertIn(rgb(PAGE), colors)
        self.assertIn(rgb(INK), colors)

    def test_figure_updates_every_tenth_of_mph(self) -> None:
        gauge = sp.Gauge(50.0)
        frames = [np.asarray(gauge.frame(value)) for value in (44.0, 44.1, 44.14, 44.2)]
        self.assertFalse(np.array_equal(frames[0], frames[1]))
        self.assertFalse(np.array_equal(frames[1], frames[3]))
        cx, cy = (int(round(value)) for value in gauge.centre)
        self.assertTrue(np.array_equal(frames[1][cy - 100 : cy + 40, cx - 150 : cx + 150], frames[2][cy - 100 : cy + 40, cx - 150 : cx + 150]))
        self.assertEqual(sorted(gauge._figures), [440, 441, 442])


if __name__ == "__main__":
    unittest.main()
