# Python 4K Route Animations & Overlays

All Python route animations share one visual design language (`route_animation/route_style.py`, `route_animation/style_constants.py`) and render 3840×2160 video at 29.97 fps (`30000/1001`) with Rec.709 color tags. Full-frame map clips always carry a quiet, leveled riding-sound bed (`-34 LUFS`, peaks under `-14 dBFS`, never digital silence); transparent overlays render as ProRes 4444 (`yuva444p10le`) with straight alpha.

## Visual Rules

| Element | Specification |
| --- | --- |
| Frame & audio | 3840×2160, 29.97 fps, leveled ambient sound bed (`route_animation/audio_bed.py`), never silent |
| Cards | Off-white (`#f0efeb`) rounded cards with soft shadow; no dark plates |
| Typography | `Impact` for titles and big figures (`#161616`); `Arial Black` for labels, place names, and axis marks; `Georgia` grey (`#6c7075`) for subtext. Card labels are orange (`#d6621c`); map labels are ink with a white halo |
| Route & elevation | Ridden route in blue (`#1d3fc4`) with a white casing; upcoming route in dark slate (`#3a3f47`). Elevation profile uses sand (`#d9d4c8`) fill, ink line, and orange (`#d6621c`) ridden fill |
| State borders | Single solid grey line (`#6c7075`) — never dashed or white |
| Titles | Plain day name (`DAY TWO`, `DAY 21`) on day cards; town name (or `RESUPPLY` when no town is within 3 km) on mid-day resupply cards |
| Figures | Distance, moving riding time (`RIDING`), and cumulative climbing are equally prominent, with metric subtext under imperial |
| Minimap | Upper-right whole-route minimap labelled `WHOLE ROUTE` with the day's stretch highlighted in blue |
| Rider field | Optional Trackleaders field: other riders as orange dots with white outline, focus rider as a large white dot with blue ring on top, plus live place counter (`NTH OF M RIDERS`, shown after 5 mi and held 5 mi before the day's end) |
| Clear route | Map viewport shifts automatically so cards, minimap, and elevation band never cover the active route |
| Ending | Count stops before any final stand ≥ 5 min, holds briefly, then ends cleanly without a fade; existing output files are never overwritten (`next_free`) |
| Telemetry overlays | Outline-only transparent speedometer (ProRes 4444, tenth-of-mph precision, auto-scaled to next 10 mph above peak) and transparent bottom elevation strip |

## CLI Reference

### 1. Ride Track, Facts, Places, and Whole Route

```bash
# Parse FIT or GPX into track.json and detect doubled-back points (no network)
python -m route_animation.route_card track ride_day_2.fit --out tmp/day2/track.json

# Query clock, elevation, grade, and stops at specific distances (no network)
python -m route_animation.route_card facts tmp/day2/track.json --km 40 120

# Query OSM road/trail/water/town names (network once, then cached beside track.json)
python -m route_animation.route_card places tmp/day2/track.json --km 0 20 40
python -m route_animation.route_card stops tmp/day2/track.json

# Build whole-route shared assets (days.json, days_table.json, box.json, borders.json, basemap.png)
python -m route_animation.route_data build --rides ./rides --out route_animation/assets/route [--fetch]

# Compute exact day figures (distance, moving/elapsed time, climbing, stops, backtracks)
python -m route_animation.route_data figures ride_day_2.fit --day 2
```

### 2. Rider Field (Trackleaders)

```bash
# Fetch race histories once (network)
python -m route_animation.riders fetch tourdivide26 --only "Grand Depart" Southbound

# Align field along a day's track (offline)
python -m route_animation.riders build --race tourdivide26 --ride ride_day_2.fit --track tmp/day2/track.json --me Rider_Name --out tmp/day2/field.json
```

### 3. Animated 4K Maps

```bash
# Opening day position map (whole route, dot, start clock, cumulative trip miles, zoom-in; <= 6 s)
python -m route_animation.day_map --day 2 --ride ride_day_2.fit --out out/day2_map.mp4
python -m route_animation.day_map --day 2 --ride ride_day_2.fit --out out/day2_map.mp4 --still 1.0 --png preview_map.png

# End-of-day recap card (20.5 s) or mid-day resupply card (--to-km)
python -m route_animation.end_card --day 2 --track tmp/day2/track.json --field tmp/day2/field.json --out out/day2_end.mp4
python -m route_animation.end_card --day 2 --track tmp/day2/track.json --to-km 188.8 --seconds 8 --out out/day2_resupply.mp4
python -m route_animation.end_card --day 2 --track tmp/day2/track.json --out out/day2_end.mp4 --still 1.0 --png preview_end.png

# Close-up zoom-17 detour loop animation (auto-detects off-route loop on track)
python -m route_animation.detour_map --track tmp/day9/track.json --out out/day9_detour.mp4
python -m route_animation.detour_map --track tmp/day9/track.json --out out/day9_detour.mp4 --still 0.97 --png preview_detour.png
```

### 4. Transparent ProRes 4444 Overlays

```bash
# Detect fast runs (> 35 mph for > 3 s) and render speedometer overlays
python -m route_animation.speedometer runs ride_day_2.fit
python -m route_animation.speedometer preview ride_day_2.fit --run 1 --out out/speedometer/
python -m route_animation.speedometer render ride_day_2.fit --start 200 --end 215 --out out/speedometer/

# Render a transparent bottom elevation strip at a given km
python -m route_animation.elevation_overlay --track tmp/day2/track.json --km 80 --seconds 4 --out out/elevation/
python -m route_animation.elevation_overlay --track tmp/day2/track.json --km 80 --still preview_elev.png
```

## Map Tiles & Offline Mode

OpenTopoMap tiles are cached in `data/tiles/` (override via `ROUTE_ANIMATION_TILES` or `--tiles`). Pass `--offline` on map commands to render strictly from cached tiles without making network requests.
