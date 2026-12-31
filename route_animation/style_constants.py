"""Shared numeric constants for 4K route animations, sound beds, and telemetry overlays."""

from __future__ import annotations

from fractions import Fraction

# Frame rate and output frame size
FOOTAGE_RATE = Fraction(30000, 1001)
FPS = float(FOOTAGE_RATE)
EXPORT_SIZE = (3840, 2160)

# Ambient riding sound bed targets (LUFS / dBFS)
AMBIENCE_LUFS = -34.0
AMBIENCE_PEAK_DB = -14.0
NO_SOUND_LUFS = -55.0

# Card durations
DAY_MAP_MAX_S = 6.0
END_CARD_S = 20.5

# Minimum clip duration
MIN_ITEM_S = 1.2
MIN_ITEM_FRAMES = 36

# Speedometer detection and gauge styling
SPEEDO_MPH = 35.0
SPEEDO_MIN_S = 3.0
SPEEDO_SMOOTH_S = 2.0
SPEEDO_GAP_S = 5.0
SPEEDO_FADE_S = 0.3
SPEEDO_CARD_PX = (640, 560)
SPEEDO_OUTLINE_PX = 6
SPEEDO_RIGHT_PX = 150
SPEEDO_BOTTOM_PX = 330
SPEEDO_ARC_CENTER_PX = 300
SPEEDO_ARC_RADIUS_PX = 210
SPEEDO_ARC_WIDTH_PX = 26
SPEEDO_ARC_START_DEG = 150.0
SPEEDO_ARC_SWEEP_DEG = 240.0
SPEEDO_TICK_MPH = 10
SPEEDO_FIGURE_PX = 190
SPEEDO_TENTH_PX = 110
SPEEDO_LABEL_PX = 52
SPEEDO_SUB_PX = 50
SPEEDO_SCALE_PX = 30
