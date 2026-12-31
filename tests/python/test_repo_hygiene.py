"""Repository hygiene checks for the standalone Python route_animation package."""

from __future__ import annotations

import importlib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODULES = (
    "route_animation",
    "route_animation.style_constants",
    "route_animation.route_style",
    "route_animation.audio_bed",
    "route_animation.route_card",
    "route_animation.route_data",
    "route_animation.riders",
    "route_animation.day_map",
    "route_animation.end_card",
    "route_animation.detour_map",
    "route_animation.speedometer",
    "route_animation.elevation_overlay",
)


class RepoHygieneTests(unittest.TestCase):
    def test_all_modules_import_cleanly(self) -> None:
        for name in MODULES:
            mod = importlib.import_module(name)
            self.assertIsNotNone(mod)

    def test_no_external_repo_references(self) -> None:
        forbidden = (
            "reframe" + "360",
            "cycling-video-" + "editor",
            "CYCLE_EDIT_" + "TILES",
            ".cursor/skills/cycle-" + "edit",
        )
        targets = [
            *(REPO / "route_animation").glob("*.py"),
            *(REPO / "tests" / "python").glob("*.py"),
            *(REPO / "docs").glob("*.md"),
            REPO / "README.md",
            REPO / "data" / "README.md",
        ]
        for path in targets:
            if path.name == Path(__file__).name:
                continue
            text = path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, text, f"{path} should stay self-contained without {token!r}")


if __name__ == "__main__":
    unittest.main()
