# Implementation Plan: GPX Route Animation Preview & Export

**Branch**: `001-gpx-route-animation` | **Date**: 2026-06-04 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-gpx-route-animation/spec.md`

## Summary

Build a browser-first **HTML preview app** that loads GPX files locally, prompts for track
selection when needed, and plays a cinematic route animation on **Mapbox GL JS** with
ridden/unridden styling, optional head marker, synchronized start-point controls, and full
transport/speed/color options. Camera choreography follows the spec: open at user start →
zoom to geographic track start → follow head with GPX-relative timing (~10s main segment) →
zoom out to full route → ~2.5s hold. **4K export** uses a **browser render path** (frame
capture + encode) as the required fallback; an **optional Node render API** accepts an
explicit user-confirmed payload for heavier exports.

## Technical Context

**Language/Version**: TypeScript 5.6+, Node.js 20 LTS (optional export server only)

**Primary Dependencies**: Mapbox GL JS v3.x, `@tmcw/togeojson` (GPX→GeoJSON), `@turf/turf`
(along, length, bearing, nearestPointOnLine, simplify), Vite 6 (dev/build)

**Storage**: In-memory only (File API + session state); no database

**Testing**: Vitest (unit: GPX parse, timing, interpolation), manual preview checklist per
`quickstart.md`; Playwright optional post-MVP

**Target Platform**: Modern desktop browsers (Chrome 120+, Firefox 120+, Safari 17+);
responsive layout; export tested on Chrome/Edge first

**Project Type**: Web application — static preview (`index.html`) + optional `server/` for
export API

**Performance Goals**: 60 fps preview on reference hardware (16GB RAM, discrete GPU);
main segment default ~10s; simplify tracks to ≤25k vertices for interactive preview;
export render may run slower than realtime (progress UI)

**Constraints**: WGS84 (EPSG:4326) coordinates; Mapbox token via `VITE_MAPBOX_TOKEN`;
`prefers-reduced-motion` disables auto camera/play; 4K = 3840×2160; GPX never uploaded for
preview; server export requires confirmation

**Scale/Scope**: Single GPX per session, one selected track; GPX activities up to ~8h
recorded time after simplification; one export job at a time

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Gate | Requirement | Status |
|------|-------------|--------|
| Spec-First | `spec.md` exists; this plan references it | ☑ Pass |
| Animation Quality | 60 fps preview target; WGS84; no path distortion | ☑ Pass |
| Incremental Scope | P1 preview → P2 controls → P3 export (see tasks phase) | ☑ Pass |
| Simplicity | Dependencies justified below; server optional | ☑ Pass |
| Accessible Web | Reduced-motion path + keyboard transport in design | ☑ Pass |

*Post-design re-check (Phase 1): all gates remain Pass; see `research.md` and `data-model.md`.*

## Project Structure

### Documentation (this feature)

```text
specs/001-gpx-route-animation/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/           # Phase 1
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
index.html                 # Preview entry
vite.config.ts
package.json
.env.example               # VITE_MAPBOX_TOKEN, optional VITE_EXPORT_API_URL

src/
├── main.ts                # Bootstrap preview app
├── config.ts              # Env, defaults (10s main, 2.5s hold)
├── gpx/
│   ├── parse.ts           # File → tracks list
│   ├── track-select.ts    # Multi-track UI
│   └── build-route.ts     # Route model + time/distance mapping
├── map/
│   ├── map-init.ts        # Mapbox map, layers, token guard
│   ├── route-layers.ts    # Ridden/unridden lines, head symbol
│   └── pick-route.ts      # Click → nearest point on line
├── animation/
│   ├── clock.ts           # Playback clock, pause, speed scale
│   ├── progress.ts          # GPX-relative position along route
│   ├── camera-program.ts  # Intro / follow / outro phases
│   └── sequencer.ts       # Phase state machine (ties to FR-009)
├── export/
│   ├── manifest.ts        # Snapshot settings for render
│   ├── client-render.ts   # 4K frame loop + encode (required path)
│   └── server-client.ts   # Optional API client + consent UI
├── ui/
│   ├── controls.ts        # Transport, slider, colors, loop, head
│   └── export-panel.ts    # Progress, path indicator, confirm dialog
└── a11y/
    └── reduced-motion.ts  # FR-016 behavior

server/                    # Optional; only if export API enabled
├── package.json
└── src/
    ├── index.ts           # POST /export/jobs
    └── render/            # Headless replay of AnimationManifest

tests/
├── unit/
│   ├── gpx-parse.test.ts
│   ├── progress.test.ts
│   └── camera-phases.test.ts
└── fixtures/
    └── sample.gpx
```

**Structure Decision**: Single Vite SPA at repo root for preview (constitution: browser-first).
Optional `server/` subfolder for server export—deployed separately, not required for P1/P2.
P3 client export lives in `src/export/`; server contract in `contracts/export-api.md`.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Mapbox GL JS (required by spec) | Map rendering, FreeCamera, line-progress, terrain | Constitution allows; lighter 2D canvas loses map context and cinematic camera |
| @turf/turf | Distance/along/nearest-point for GPX timing and pick | Hand-rolled geodesy error-prone for long tracks |
| ffmpeg.wasm or WebCodecs muxer (client export) | MP4 4K without mandatory server | Canvas download-only gives images not video; server-only violates FR browser path |
| Optional Express server | Optional faster/reliable 4K when user consents | Browser-only sufficient for MVP but spec requires non-server export + optional API |

## Phase 0 / Phase 1 Outputs

| Artifact | Path | Status |
|----------|------|--------|
| Research | [research.md](./research.md) | Complete |
| Data model | [data-model.md](./data-model.md) | Complete |
| Contracts | [contracts/](./contracts/) | Complete |
| Quickstart | [quickstart.md](./quickstart.md) | Complete |

**Next command**: `/speckit-tasks` to generate `tasks.md`.
