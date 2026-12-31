"""Unit tests for the transparent elevation profile strip overlay."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from route_animation import elevation_overlay as ev


def sample_track() -> list[dict[str, float]]:
    rows = []
    for i in range(400):
        rows.append({
            "t": float(i * 10),
            "lat": 50.0 - i * 0.001,
            "lon": -115.0,
            "ele": 1000.0 + 300.0 * float(np.sin(i / 40.0)),
            "km": i * 0.25,
        })
    return rows


class ElevationOverlayTests(unittest.TestCase):
    def test_strip_fills_orange_to_current_distance(self) -> None:
        track = sample_track()
        km_now = 50.0
        image = np.asarray(ev.strip(track, km_now))
        orange = np.array([int(ev.RS.ORANGE[i : i + 2], 16) for i in (1, 3, 5)])
        is_orange = (np.abs(image[..., :3].astype(int) - orange).sum(axis=2) < 40) & (image[..., 3] > 200)
        columns = np.nonzero(is_orange.any(axis=0))[0]
        self.assertGreater(len(columns), 0)
        self.assertAlmostEqual(columns.max() / image.shape[1], km_now / track[-1]["km"], delta=0.03)

    def test_render_writes_prores_4444_alpha_and_does_not_overwrite(self) -> None:
        track = sample_track()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / ev.overlay_name(50.0, 6, track[-1]["km"])
            made = ev.render(track, 50.0, 6, target, size=(384, 216))
            probe = json.loads(
                subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt,nb_frames,width", "-of", "json", str(made)],
                    capture_output=True,
                    text=True,
                ).stdout
            )["streams"][0]
            self.assertEqual((probe["codec_name"], probe["width"], int(probe["nb_frames"])), ("prores", 384, 6))
            self.assertTrue(probe["pix_fmt"].startswith("yuva"))
            stamp = made.stat().st_mtime_ns
            ev.render(track, 50.0, 6, target, size=(384, 216))
            self.assertEqual(made.stat().st_mtime_ns, stamp)

    def test_cli_still_preview(self) -> None:
        track = sample_track()
        with tempfile.TemporaryDirectory() as folder:
            track_file = Path(folder) / "track.json"
            track_file.write_text(json.dumps(track), encoding="utf-8")
            still = Path(folder) / "elev.png"
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = ev.main(["--track", str(track_file), "--km", "40", "--still", str(still)])
            self.assertEqual(code, 0)
            self.assertTrue(still.is_file())
            self.assertEqual(json.loads(out.getvalue())["km"], 40.0)


if __name__ == "__main__":
    unittest.main()
