"""The end-of-day card: its name, where its count stops, its figures, its sound, and that it never writes over a file.

Frames are rendered small (480x270) with no map picture, so nothing here touches the network or takes long.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from route_animation import end_card, route_card, route_style
from route_animation.audio_bed import decode, lufs
from route_animation.riders import Field
from route_animation.style_constants import AMBIENCE_LUFS, END_CARD_S, NO_SOUND_LUFS

SMALL = (480, 270)


def day_track(km=40.0, minutes=240, stand_min=10, after_km=0.3):
    """South-east at an even pace with a climb in the middle, a stand of ``stand_min`` minutes, then a short roll on."""
    rows = []
    for second in range(0, minutes * 60 + 1, 10):
        done = km * second / (minutes * 60)
        rows.append({"t": float(second), "lat": 10.0 - done / 111.2, "lon": 10.0 + 0.4 * done / 111.2, "ele": 1000.0 + 300.0 * np.sin(np.pi * done / km) ** 2,
                     "km": done, "unix": 1_781_349_070.0 + second})
    last = rows[-1]
    stood = last["t"] + stand_min * 60
    rows.append({**last, "t": stood, "unix": last["unix"] + stand_min * 60})
    for step in range(1, 7):
        rows.append({**last, "t": stood + step * 10, "km": km + after_km * step / 6, "lat": last["lat"] - after_km * step / 6 / 111.2, "unix": last["unix"] + stand_min * 60 + step * 10})
    return rows


def route_files(folder: Path, track) -> dict:
    """A whole route of three days around the track, as the minimap reads it."""
    today = [[round(row["lon"], 4), round(row["lat"], 4)] for row in track[::20]]
    before = [[today[0][0] - 0.3 + 0.03 * i, today[0][1] + 0.5 - 0.05 * i] for i in range(11)]
    after = [[today[-1][0] + 0.03 * i, today[-1][1] - 0.05 * i] for i in range(11)]
    (folder / "days.json").write_text(json.dumps({"1": before, "2": today, "3": after}), encoding="utf-8")
    (folder / "box.json").write_text(json.dumps({"west": 5.0, "east": 15.0, "south": 7.0, "north": 12.0}), encoding="utf-8")
    return {"days": folder / "days.json", "base_box": folder / "box.json", "base_picture": folder / "no_picture.png", "tiles": folder / "tiles"}


class ClimbTests(unittest.TestCase):
    def test_a_steady_climb_adds_up_and_a_descent_adds_nothing(self):
        up = np.linspace(1000.0, 1100.0, 200)
        down = np.linspace(1100.0, 1000.0, 200)
        total = end_card.climb_m(np.concatenate([up, down]))
        self.assertAlmostEqual(float(total[-1]), 100.0, delta=4.0)  # smoothing rounds off the peak a little
        self.assertTrue(np.all(np.diff(total) >= 0))

    def test_noise_is_not_counted_as_climbing_when_flat(self):
        rng = np.random.default_rng(1)
        flat = 1000.0 + rng.normal(0, 0.5, 2000)
        self.assertLess(float(end_card.climb_m(flat)[-1]), 60.0)


class WindowTests(unittest.TestCase):
    def test_route_stays_off_the_card_and_the_minimap(self):
        lat = np.linspace(51.2, 49.5, 400)
        lon = -115.6 + 0.5 * np.sin(np.linspace(0, 3, 400))
        squeeze = 0.64
        aspect = 3840 / (2160 * (1 - end_card.BAND_TOP))
        m_lat, m_lon, half_h, half_w, _ = end_card.clear_window(lat, lon, squeeze, aspect)
        x = (lon - (m_lon - half_w)) / (2 * half_w)
        y = end_card.BAND_TOP + (1 - end_card.BAND_TOP) * (lat - (m_lat - half_h)) / (2 * half_h)
        for x0, y0, x1, y1 in (end_card.CARD, end_card.MINI):
            self.assertFalse(((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)).any())
        self.assertGreater(float(y.min()), end_card.BAND_TOP)
        # The card with the trip total is taller: the route stays off that one too.
        tall = end_card.card_box(True)
        m_lat, m_lon, half_h, half_w, _ = end_card.clear_window(lat, lon, squeeze, aspect, card=tall)
        x = (lon - (m_lon - half_w)) / (2 * half_w)
        y = end_card.BAND_TOP + (1 - end_card.BAND_TOP) * (lat - (m_lat - half_h)) / (2 * half_h)
        for x0, y0, x1, y1 in (tall, end_card.MINI):
            self.assertFalse(((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)).any())


class StyleTests(unittest.TestCase):
    def test_colours_convert(self):
        self.assertEqual(route_style.rgb("#d6621c"), (0xD6, 0x62, 0x1C))
        self.assertEqual(route_style.bgr("#d6621c"), (0x1C, 0x62, 0xD6))

    def test_a_day_is_named_in_words_up_to_twenty(self):
        self.assertEqual([route_style.day_title(n) for n in (1, 2, 13, 20, 21, 30)], ["DAY ONE", "DAY TWO", "DAY THIRTEEN", "DAY TWENTY", "DAY 21", "DAY 30"])
        with self.assertRaises(ValueError):
            route_style.day_title(0)

    def test_a_file_that_exists_gets_the_next_free_letter(self):
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / "td2_end.mp4"
            self.assertEqual(route_style.next_free(first), first)
            first.write_bytes(b"x")
            self.assertEqual(route_style.next_free(first).name, "td2_end_b.mp4")
            (Path(folder) / "td2_end_b.mp4").write_bytes(b"x")
            self.assertEqual(route_style.next_free(first).name, "td2_end_c.mp4")
            # a name that already carries a letter goes on from it, never back to a free earlier one
            self.assertEqual(route_style.next_free(Path(folder) / "td2_end_b.mp4").name, "td2_end_c.mp4")
            (Path(folder) / "x_z.mp4").write_bytes(b"x")
            self.assertEqual(route_style.next_free(Path(folder) / "x_z.mp4").name, "x_aa.mp4")

    def test_the_card_length_is_the_shared_number(self):
        self.assertEqual(end_card.SECONDS, END_CARD_S)


class CountTests(unittest.TestCase):
    def test_the_count_stops_when_the_riding_stops(self):
        track = day_track(km=40.0, stand_min=10, after_km=0.3)
        stop = route_card.count_end(track)
        self.assertEqual(stop["km"], 40.0)           # not 40.3, where the file ends after the stand
        self.assertGreaterEqual(stop["stood_s"], 600)

    def test_a_short_stand_or_a_long_ride_after_it_does_not_end_the_day(self):
        self.assertEqual(route_card.count_end(day_track(km=40.0, stand_min=3, after_km=0.34))["km"], 40.3)   # 3 minutes is a pause
        self.assertEqual(route_card.count_end(day_track(km=40.0, stand_min=10, after_km=1.56))["km"], 41.5)  # he rode on

    def test_the_last_whole_tenth(self):
        track = day_track(km=40.07, stand_min=10, after_km=0.2)
        self.assertEqual(route_card.count_end(track)["km"], 40.0)


class RenderTests(unittest.TestCase):
    def render(self, folder: Path, track, **more):
        files = route_files(folder, track)
        report = {}
        with mock.patch.object(route_card, "TILE_FALLBACKS", ()):
            path = end_card.render_end_card(track, more.pop("features", {}), more.pop("target", folder / "td2_end.mp4"), title=more.pop("title", route_style.day_title(2)),
                                            size=SMALL, network=False, plain=more.pop("plain", True), report=report, **files, **more)
        return path, report

    def test_a_still_carries_the_day_and_the_same_figures_as_the_day_figures(self):
        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            path, report = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "look.png")
            from PIL import Image

            with Image.open(path) as picture:
                self.assertEqual(picture.size, SMALL)
        self.assertEqual(report["title"], "DAY TWO")
        figures = route_card.day_figures(track)
        for key in ("km", "miles", "elapsed", "climb_m", "climb_ft"):
            self.assertEqual(report["figures"][key], figures[key], key)
            self.assertEqual(report["still"][key], figures[key], key)
        self.assertEqual(report["count_stops"]["km"], 40.0)
        self.assertEqual(report["card_reads"]["miles"], f"{40.0 / 1.609344:.1f}")
        self.assertEqual(report["card_reads"]["riding"], "4:00")

    def test_the_trip_total_counts_up_under_the_days_figures(self):
        # His note of 2026-12-09: the trip's total mileage on the start and the end animation.
        from PIL import Image

        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            whole, report = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "whole.png", trip_before_mi=804.3)
            _half, half = self.render(Path(folder), track, still=0.5, still_path=Path(folder) / "half.png", trip_before_mi=804.3)
            plain, without = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "plain.png")
            # The two pictures differ where the trip's row is (its label and its figures), and nowhere in the day's own figures above it.
            with Image.open(whole) as with_row, Image.open(plain) as no_row:
                a, b = np.asarray(with_row.convert("L"), dtype=int), np.asarray(no_row.convert("L"), dtype=int)
            left, right = int(end_card.CARD[0] * SMALL[0]), int(end_card.CARD[2] * SMALL[0])
            rows = lambda low, high: slice(int((1 - high) * SMALL[1]), int((1 - low) * SMALL[1]))  # noqa: E731
            trip_row = np.abs(a - b)[rows(end_card.CARD[1] - end_card.TRIP_ROW + 0.01, end_card.CARD[1] - 0.005), left:right]
            figures_row = np.abs(a - b)[rows(end_card.CARD[1] + 0.02, 0.85), left:right]
            self.assertGreater(int((trip_row > 60).sum()), 20)
            self.assertEqual(int((figures_row > 60).sum()), 0)
        day_miles = report["figures"]["miles"]
        self.assertEqual(report["trip"], {"before_mi": 804.3, "total_mi": round(804.3 + day_miles, 1),
                                          "card_reads": ["TRIP TOTAL", f"{804.3 + day_miles:,.1f} MILES", f"{(804.3 + day_miles) * 1.609344:,.1f} km"]})
        self.assertEqual(half["trip"]["total_mi"], report["trip"]["total_mi"])           # the report is the final figure, whatever the still
        self.assertLess(half["still"]["miles"], day_miles)                                # the count was half way when that still was drawn
        self.assertIsNone(without["trip"])
        self.assertEqual(end_card.card_box(False), end_card.CARD)
        self.assertAlmostEqual(end_card.CARD[1] - end_card.card_box(True)[1], end_card.TRIP_ROW)

    def test_the_command_puts_the_trip_total_on_an_end_of_day_card_and_on_no_other(self):
        import contextlib
        import io

        track = day_track()
        got = []
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(end_card, "render_end_card", side_effect=lambda *a, **k: got.append(k.get("trip_before_mi"))), \
                mock.patch.object(end_card, "load_track", return_value=track), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            out = str(Path(folder) / "end.mp4")
            end_card.main(["--ride", "day.fit", "--day", "6", "--out", out])                           # the committed table: 804.3 before Day Six
            end_card.main(["--ride", "day.fit", "--day", "6", "--out", out, "--no-trip-total"])
            end_card.main(["--ride", "day.fit", "--day", "6", "--out", out, "--to-km", "20"])          # a mid-day card
            end_card.main(["--ride", "day.fit", "--day", "1", "--out", out])                           # the first day: the total is the day's own figure
            end_card.main(["--ride", "day.fit", "--day", "6", "--out", out, "--trip-before", "12.5"])
            with self.assertRaises(SystemExit):                                                        # day 14 is inside day 13's file: said, not left off
                end_card.main(["--ride", "day.fit", "--day", "14", "--out", out])
        self.assertEqual(got, [804.3, None, None, None, 12.5])

    def test_no_day_one_is_left_in_the_code(self):
        text = Path(end_card.__file__).read_text(encoding="utf-8")
        self.assertNotIn('"DAY ONE"', text)
        self.assertNotIn("tmp/intro", text)

    def test_end_km_and_to_km_move_where_the_count_stops(self):
        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            _, given = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "a.png", end_km=40.3)
            _, mid = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "b.png", to_km=20.0)
            with self.assertRaises(ValueError):
                self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "c.png", end_km=55.0)
        self.assertEqual(given["figures"]["km"], 40.3)
        self.assertEqual(given["figures"]["elapsed"], "4:11")            # the ten minutes standing and the roll on
        self.assertEqual(mid["figures"]["km"], 20.0)
        self.assertEqual(mid["figures"]["elapsed"], "2:00")
        self.assertIn("a mid-day card to km 20.0", mid["count_stops"]["why"])

    def test_riding_is_the_moving_time_and_a_resupply_card_stops_when_he_arrived(self):
        # 20 km in two hours, half an hour at the store with the distance creeping 0.1 km, then 20 km more.
        rows = [row for row in day_track(km=20.0, minutes=120, stand_min=0, after_km=0.0)[:-7]]
        last = rows[-1]
        for step in range(1, 181):
            rows.append({**last, "t": last["t"] + step * 10, "km": last["km"] + 0.1 * step / 180, "unix": last["unix"] + step * 10})
        stood = rows[-1]
        for step in range(1, 721):
            rows.append({**stood, "t": stood["t"] + step * 10, "km": stood["km"] + 20.0 * step / 720, "lat": stood["lat"] - 20.0 * step / 720 / 111.2,
                         "unix": stood["unix"] + step * 10})
        with tempfile.TemporaryDirectory() as folder:
            _, whole = self.render(Path(folder), rows, still=1.0, still_path=Path(folder) / "a.png")
            _, store = self.render(Path(folder), rows, still=1.0, still_path=Path(folder) / "b.png", to_km=20.1)
        # Before: RIDING read the clock, 4:30, with the half hour at the store in it.
        self.assertEqual(whole["card_reads"]["riding"], "4:00")
        self.assertEqual(whole["figures"]["elapsed"], "4:30")
        self.assertEqual(route_card.day_figures(rows)["moving"], whole["card_reads"]["riding"])
        # Before: the count stopped at 20.1 km, when he left the store (2:30 on the clock).
        self.assertEqual(store["figures"]["km"], 20.0)
        self.assertEqual((store["figures"]["elapsed"], store["card_reads"]["riding"]), ("2:00", "2:00"))

    def test_the_clip_has_sound_for_its_whole_length_and_is_never_written_over(self):
        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            first, report = self.render(Path(folder), track, seconds=1.0)
            second, _ = self.render(Path(folder), track, seconds=1.0)
            self.assertEqual((first.name, second.name), ("td2_end.mp4", "td2_end_b.mp4"))
            kept = first.read_bytes()
            forced, _ = self.render(Path(folder), track, seconds=1.0, force=True)
            self.assertEqual(forced, first)
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(second)], capture_output=True, check=True).stdout)
            sound = decode(second)
        self.assertTrue(kept)
        kinds = {stream["codec_type"]: stream for stream in probe["streams"]}
        self.assertEqual((kinds["video"]["width"], kinds["video"]["height"], kinds["video"]["r_frame_rate"]), (480, 270, "30000/1001"))
        self.assertAlmostEqual(float(kinds["audio"]["duration"]), float(kinds["video"]["duration"]), delta=0.06)
        self.assertAlmostEqual(report["sound"]["lufs"], AMBIENCE_LUFS, delta=4.0)   # a second of sound, half of it fading
        # the report gives what the file holds: 30 frames, 1.001 s, never the 1.0 asked for
        self.assertEqual(int(kinds["video"]["nb_frames"]), report["frames"])
        self.assertEqual((report["frames"], report["seconds"]), (30, 1.001))
        self.assertLessEqual(round(report["label_end"] * 30000 / 1001), report["frames"])
        # never digital silence: the middle of the clip is riding sound
        self.assertGreater(lufs(sound[int(0.3 * 48000) : int(0.7 * 48000)]), NO_SOUND_LUFS)

    def test_a_card_with_no_map_is_an_error_unless_plain_is_asked_for(self):
        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(RuntimeError) as caught:
                self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "a.png", plain=False)
        self.assertIn("--plain", str(caught.exception))

    def test_the_field_counts_the_riders_whose_tracker_reported(self):
        track = day_track()
        data = {"track_start": 0.0, "race_start": -80000.0, "reported": 5, "day_km": [0.0, 40.3],
                "riders": [{"name": "ahead", "t": [0.0, 15000.0], "km": [5.0, 60.0]}, {"name": "behind", "t": [0.0, 15000.0], "km": [-30.0, 10.0]}]}
        path = {"lat": np.array([10.5, 10.0, 9.4]), "lon": np.array([9.8, 10.0, 10.25]), "km": np.array([-60.0, 0.0, 70.0])}
        with tempfile.TemporaryDirectory() as folder:
            _, report = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "a.png", field=Field(data, path))
        self.assertEqual(report["place"], ("2ND", "OF 6 RIDERS"))

    def test_a_hold_after_the_drawing_makes_the_card_longer_and_not_the_drawing_slower(self):
        # TD-9: his takes over the recap card run 31 s. The card stays on longer; its sound runs to the end.
        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            path, report = self.render(Path(folder), track, seconds=1.0, hold_after_s=0.5)
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)], capture_output=True, check=True).stdout)
        kinds = {stream["codec_type"]: stream for stream in probe["streams"]}
        self.assertEqual((report["frames"], int(kinds["video"]["nb_frames"])), (45, 45))
        self.assertAlmostEqual(float(kinds["audio"]["duration"]), float(kinds["video"]["duration"]), delta=0.06)

    def test_the_card_reads_the_field_that_started(self):
        # His note on TD-9 v1.9: "Update the placements in the map animations (16/XXX to be the starting number of rider".
        # 153 trackers reported on day nine of a start of 214, and the card read "16TH OF 154 RIDERS".
        track = day_track()
        data = {"track_start": 0.0, "race_start": -80000.0, "reported": 5, "asked": 9, "day_km": [0.0, 40.3],
                "riders": [{"name": "ahead", "t": [0.0, 15000.0], "km": [5.0, 60.0]}, {"name": "behind", "t": [0.0, 15000.0], "km": [-30.0, 10.0]}]}
        path = {"lat": np.array([10.5, 10.0, 9.4]), "lon": np.array([9.8, 10.0, 10.25]), "km": np.array([-60.0, 0.0, 70.0])}
        self.assertEqual(Field(data, path).starters, 10)
        with tempfile.TemporaryDirectory() as folder:
            _, report = self.render(Path(folder), track, still=1.0, still_path=Path(folder) / "a.png", field=Field(data, path))
        self.assertEqual(report["place"], ("2ND", "OF 10 RIDERS"))

    def test_the_command_reads_the_towns_beside_the_track_and_says_how_to_get_them(self):
        import contextlib
        import io

        track = day_track()
        with tempfile.TemporaryDirectory() as folder:
            route = Path(folder) / "route"
            route.mkdir()
            (route / "track.json").write_text(json.dumps(track), encoding="utf-8")
            towns = {"places": [{"name": "Elkford", "kind": "town", "lat": 10.0, "lon": 10.0}]}
            got = []
            with mock.patch.object(end_card, "render_end_card", side_effect=lambda track, features, *a, **k: got.append(features)), \
                    mock.patch.object(end_card, "load_track", return_value=track):
                said = io.StringIO()
                with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
                    end_card.main(["--ride", "day.fit", "--day", "2", "--out", str(Path(folder) / "end.mp4")])
                self.assertIn("--track W/route/track.json", said.getvalue())       # not "run route_card places", which would not help
                (route / "map_features.json").write_text(json.dumps(towns), encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    end_card.main(["--track", str(route / "track.json"), "--day", "2", "--out", str(Path(folder) / "end.mp4")])
        self.assertEqual(got[0], {})
        self.assertEqual(got[1]["places"][0]["name"], "Elkford")

    def test_a_long_place_name_is_set_smaller_until_it_ends_before_the_day_beside_it(self):
        # TD-10: "STEAMBOAT SPRINGS" at the size of "WAMSUTTER" ran under "DAY TEN" on the Steamboat Springs card.
        self.assertEqual(end_card.fitted_size(0.20, 0.30, 64.0), 64.0)
        self.assertAlmostEqual(end_card.fitted_size(0.40, 0.30, 64.0), 48.0)
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        figure = plt.figure(figsize=(12.8, 7.2), dpi=50)
        try:
            tag = figure.text(0.381, 0.946, "DAY TEN", fontsize=22 / 3, ha="right", va="top")
            heading = figure.text(0.047, 0.96, "STEAMBOAT SPRINGS", fontsize=64 / 3 * 2.2, va="top")
            left, right = end_card._extent(figure, heading)
            room_to = end_card._extent(figure, tag)[0] - end_card.TITLE_GAP
            self.assertGreater(right, room_to)
            heading.set_fontsize(end_card.fitted_size(right - left, room_to - left, heading.get_fontsize()))
            self.assertLessEqual(end_card._extent(figure, heading)[1], room_to + 0.002)
        finally:
            plt.close(figure)

    def test_a_card_that_counts_other_miles_than_the_days_table_says_so(self):
        table = [{"day": 9, "covers": [9], "miles": 180.3}, {"day": 10, "covers": [10], "miles": 138.9}, {"day": 13, "covers": [13, 14], "miles": 253.3}]
        problem = end_card.table_disagrees(table, 10, {"figures": {"miles": 139.0}})
        self.assertIn("day 10 at 138.9 miles and this card counts 139.0", problem)
        self.assertEqual(end_card.table_disagrees(table, 9, {"figures": {"miles": 180.3}}), "")
        # A file that holds two days has no figure of its own for the first: nothing to compare.
        self.assertEqual(end_card.table_disagrees(table, 13, {"figures": {"miles": 120.0}}), "")
        self.assertEqual(end_card.table_disagrees([], 10, {"figures": {"miles": 139.0}}), "")

    def test_a_resupply_card_is_named_for_its_town_with_the_day_smaller(self):
        import contextlib
        import io

        track = day_track()
        at = route_card.at_km(track, 20.0)
        with tempfile.TemporaryDirectory() as folder:
            route = Path(folder) / "route"
            route.mkdir()
            (route / "track.json").write_text(json.dumps(track), encoding="utf-8")
            got = []
            with mock.patch.object(end_card, "render_end_card", side_effect=lambda *a, **k: got.append((k["title"], k["subtitle"]))):
                for towns in ([{"name": "Eureka", "kind": "town", "lat": at["lat"] + 0.005, "lon": at["lon"]}], []):
                    (route / "map_features.json").write_text(json.dumps({"places": towns}), encoding="utf-8")
                    with contextlib.redirect_stdout(io.StringIO()):
                        end_card.main(["--track", str(route / "track.json"), "--day", "2", "--to-km", "20", "--out", str(Path(folder) / "r.mp4")])
                    if not towns:      # a place the map has no town for, named by hand: still a card of the day
                        with contextlib.redirect_stdout(io.StringIO()):
                            end_card.main(["--track", str(route / "track.json"), "--day", "2", "--to-km", "20", "--title", "SARGENTS",
                                           "--out", str(Path(folder) / "s.mp4")])
                with contextlib.redirect_stdout(io.StringIO()):
                    end_card.main(["--track", str(route / "track.json"), "--day", "2", "--out", str(Path(folder) / "e.mp4")])
        # Before: the resupply card was titled DAY TWO, like the end of the day.
        self.assertEqual(got, [("EUREKA", "DAY TWO"), ("RESUPPLY", "DAY TWO"), ("SARGENTS", "DAY TWO"), ("DAY TWO", "")])

    def test_borders_fall_back_to_the_committed_lines(self):
        own = [[[49.0, -115.0], [49.0, -114.0]]]
        self.assertEqual(end_card.border_lines({"borders": own}), (own, "map_features"))
        with tempfile.TemporaryDirectory() as folder:
            kept = Path(folder) / "borders.json"
            kept.write_text(json.dumps({"lines": [[[49.0, -116.0], [49.0, -113.0]]]}), encoding="utf-8")
            self.assertEqual(end_card.border_lines({}, kept), ([[[49.0, -116.0], [49.0, -113.0]]], "natural_earth"))
            self.assertEqual(end_card.border_lines({}, Path(folder) / "none.json"), ([], "none"))

    def test_the_defaults_point_at_the_durable_homes(self):
        for path in (end_card.DAYS, end_card.BASE_BOX, end_card.BASE_PICTURE, end_card.BORDERS):
            self.assertNotIn("tmp", Path(path).parts)
        self.assertTrue(end_card.DAYS.exists() and end_card.BASE_BOX.exists(), "the committed route files are missing")


if __name__ == "__main__":
    unittest.main()
