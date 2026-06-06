# Quickstart: GPX Route Animation

**Date**: 2026-06-04

## Prerequisites

- Node.js 20+
- Mapbox access token ([account.mapbox.com](https://account.mapbox.com/))

## Setup

```bash
cd c:\Users\gener\Documents\route-animation
npm install
cp .env.example .env
# Set VITE_MAPBOX_TOKEN=pk....
npm run dev
```

Open the URL Vite prints (default `http://localhost:5173`).

## Manual validation (P1 — Preview)

1. Load `tests/fixtures/sample.gpx` (or any activity GPX).
2. If multiple tracks appear, select one in the track dropdown.
3. Press **Play** — verify:
   - View opens at start (default: beginning of route).
   - Camera zooms toward geographic start of track.
   - Route draws with ridden/unridden colors; head visible if enabled.
   - Camera follows position; main segment ~10s for a typical ride.
   - Outro zooms to full route; brief hold at end.
4. Set start slider to ~50%, click **Restart** — intro opens at mid-route point, still zooms
   to geographic start, progress begins at 50%.

## Manual validation (P2 — Controls)

- **Pause/Resume** (`Space`), **Restart** (`R`), **Loop** (`L`).
- Change colors — immediate update on map.
- Disable head — marker disappears.
- Click route on map — slider syncs; next play starts from clicked point.

## Manual validation (P3 — Export)

**Client export** (no `VITE_EXPORT_API_URL`):

1. Configure colors/speed/start.
2. Click **Export 4K (this device)**.
3. Wait for progress; download MP4.
4. Verify 3840×2160 in file properties; one play-through only with loop on.

**Server export** (optional):

```bash
# Terminal 2
cd server && npm install && npm run dev
```

Set `VITE_EXPORT_API_URL=http://localhost:3001`, confirm consent dialog, export, download.

## Reduced motion

Enable in OS: Settings → Accessibility → Display → Animation effects off (Windows) or
Reduce motion (macOS). Reload page — map shows full route static; no auto camera motion.

## Troubleshooting

| Issue | Check |
|-------|--------|
| Blank map | `VITE_MAPBOX_TOKEN` in `.env` |
| "Select a track" | Multi-track GPX; pick from dropdown |
| Export fails | WebCodecs support (use Chrome); try lowering points via smaller GPX |
| Stutter on huge GPX | Simplification should run; file may need shorter activity |

## Reference docs

- [plan.md](./plan.md) — architecture
- [spec.md](./spec.md) — requirements
- [research.md](./research.md) — technology decisions
