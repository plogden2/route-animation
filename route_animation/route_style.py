"""Shared visual style for every route animation: opening map, end-of-day card, detour map, and overlays.

One place for the palette, the fonts, the day's name and the non-overwriting file-naming rule, so every animation
shares the same look. See `docs/route-animations.md` for the design rules in words.
"""
from __future__ import annotations

import re
from pathlib import Path

# Card and map palette.
PAGE = "#f0efeb"    # off-white card and band
SAND = "#d9d4c8"    # elevation profile area
INK = "#161616"     # text, rules, elevation line
GREY = "#6c7075"    # subtext, state borders
ORANGE = "#d6621c"  # labels, progress on the elevation profile
BLUE = "#1d3fc4"    # the route drawn so far
AHEAD = "#3a3f47"   # the route not ridden yet, under a white casing

FONTS = Path("C:/Windows/Fonts")
HEADING = "impact.ttf"      # titles and big figures
LABEL = "ariblk.ttf"        # small caps labels, place names, axis marks
BODY = "georgia.ttf"        # subtext under a figure

# Bottom elevation band height as a fraction of the 16:9 frame height.
BAND_TOP = 0.22

_WORDS = (
    "ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN",
    "ELEVEN", "TWELVE", "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN", "SEVENTEEN", "EIGHTEEN",
    "NINETEEN", "TWENTY",
)


def rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))


def bgr(color: str) -> tuple[int, int, int]:
    r, g, b = rgb(color)
    return b, g, r


def day_title(day: int) -> str:
    """Plain name of a day on a card: 'DAY TWO' in words up to twenty, then 'DAY 21'."""
    if day < 1:
        raise ValueError("a day is numbered from 1")
    return f"DAY {_WORDS[day]}" if day < len(_WORDS) else f"DAY {day}"


STOP_TITLE = "RESUPPLY"
STOP_PLACE_KM = 3.0  # a town this close to the stop names the card


def stop_title(place: str | None = None) -> str:
    """Title of a mid-day (resupply) card: the town it stops in, or ``STOP_TITLE``."""
    return str(place).upper() if place else STOP_TITLE


def next_free(path: Path | str) -> Path:
    """This path when nothing is there, else the same name with the next free letter suffix:
    `day2_end.mp4`, `day2_end_b.mp4`, `day2_end_c.mp4`."""
    path = Path(path)
    if not path.exists():
        return path
    match = re.fullmatch(r"(.*)_([a-z]{1,2})", path.stem)
    base, letter = (match.group(1), match.group(2)) if match else (path.stem, "a")

    def number(letters: str) -> int:
        value = 0
        for char in letters:
            value = value * 26 + (ord(char) - 96)
        return value

    def letters(value: int) -> str:
        out = ""
        while value > 0:
            value, rest = divmod(value - 1, 26)
            out = chr(97 + rest) + out
        return out

    for value in range(number(letter) + 1, 26 * 27 + 1):
        candidate = path.with_name(f"{base}_{letters(value)}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"no free letter left for {path}")
