# Route Animation

Animate GPX routes in the browser with Mapbox GL JS: cinematic camera, ridden/unridden line styling, playback controls, and optional 4K MP4 export.

## Prerequisites

- **Node.js 18+** (20 LTS recommended). Vite 6 will not start on Node 16.
- [Mapbox access token](https://account.mapbox.com/access-tokens/)

If `npm run dev` fails with `node:fs/promises` / `constants`, upgrade Node:

```bash
node -v   # must be v18.0.0 or higher
```

With [nvm-windows](https://github.com/coreybutler/nvm-windows) or nvm: `nvm install 20` then `nvm use 20` (this repo includes `.nvmrc` set to `20`).

## Setup

```bash
npm install
cp .env.example .env
# Edit .env and set VITE_MAPBOX_TOKEN=pk....
```

## Run preview

```bash
npm run dev
```

Open the URL shown (typically `http://localhost:5173`), load a `.gpx` file, select a track if prompted, and press **Play**.

## Tests

```bash
npm test
```

## Build

```bash
npm run build
npm run preview
```

## 4K export (browser)

Use **Export (browser)** in the sidebar. Requires WebCodecs (Chrome/Edge recommended). Export runs one full animation cycle at 3840×2160; loop is ignored for export duration.

## Optional server export

```bash
cd server && npm install && npm start
```

Set in `.env`:

```env
VITE_EXPORT_API_URL=http://localhost:3001
```

Confirm the upload checkbox before **Export (server)**. See [specs/001-gpx-route-animation/contracts/export-api.md](specs/001-gpx-route-animation/contracts/export-api.md).

## Documentation

- Plan: [specs/001-gpx-route-animation/plan.md](specs/001-gpx-route-animation/plan.md)
- Quickstart: [specs/001-gpx-route-animation/quickstart.md](specs/001-gpx-route-animation/quickstart.md)
- Constitution: [.specify/memory/constitution.md](.specify/memory/constitution.md)
- Python 4K Route Animations & Overlays: [docs/route-animations.md](docs/route-animations.md)

## Python 4K Route Animations & Overlays

In addition to the browser Mapbox GL JS app, this repository includes the standalone `route_animation` Python package for offline/4K route videos and transparent ProRes 4444 telemetry overlays:

- **Opening position map** (`python -m route_animation.day_map`)
- **End-of-day & resupply recap cards** (`python -m route_animation.end_card`) with rider-field tracking (`python -m route_animation.riders`)
- **Close-up detour loop maps** (`python -m route_animation.detour_map`)
- **Transparent speedometer & elevation overlays** (`python -m route_animation.speedometer`, `python -m route_animation.elevation_overlay`)
- **Track, place, border, and whole-route tools** (`python -m route_animation.route_card`, `python -m route_animation.route_data`)

### Python setup & tests

Requires Python 3.11+ and `ffmpeg` / `ffprobe` on `PATH`:

```bash
pip install -r requirements.txt
python -m unittest discover -s tests/python
```

See [docs/route-animations.md](docs/route-animations.md) for visual rules and full CLI examples, and [data/README.md](data/README.md) for local tile/rider caches.

## Keyboard

| Key | Action |
|-----|--------|
| Space | Play / pause |
| R | Restart |
| L | Toggle loop |
