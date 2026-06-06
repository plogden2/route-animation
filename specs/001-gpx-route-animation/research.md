# Research: GPX Route Animation Preview & Export

**Date**: 2026-06-04 | **Plan**: [plan.md](./plan.md)

## 1. Map rendering & camera choreography

**Decision**: Mapbox GL JS v3 with **FreeCamera API** (`getFreeCameraOptions` /
`setFreeCameraOptions`) for intro, follow, and outro; custom eased transitions (not `flyTo`
handoff) between phases per Mapbox journey-animation guidance.

**Rationale**: Official [free-camera-path](https://docs.mapbox.com/mapbox-gl-js/example/free-camera-path/)
and [cinematic route blog](https://www.mapbox.com/blog/building-cinematic-route-animations-with-mapboxgl)
match FR-009. `computeCameraPosition` + lerp reduces jitter on follow.

**Alternatives considered**:
- `easeTo` / `flyTo` only — rejected: hard to chain smoothly into FreeCamera follow.
- Leaflet — rejected: spec mandates Mapbox; weaker 3D/camera.

## 2. Route progress (ridden / unridden)

**Decision**: Single `LineString` GeoJSON layer using **`line-gradient`** with
`line-progress` expression driven by normalized distance `[0, progress]`; ridden color below
progress, unridden above. Optional **head** = `circle` symbol layer at current coordinate from
`turf.along`.

**Rationale**: Mapbox-native, GPU-friendly, updates every frame without splitting geometry.

**Alternatives considered**:
- Two separate LineString features truncated each frame — more CPU on long tracks.
- Canvas overlay — rejected: duplicates map projection work.

## 3. GPX parsing & timing

**Decision**: `@tmcw/togeojson` to parse GPX → GeoJSON features; extract `<trk>` segments for
track picker. Build **Route** model with cumulative distance; timing from `<time>` deltas when
present, else uniform by distance. **Simplify** with `turf.simplify` when vertex count
>25,000 (tolerance tuned in implementation).

**Rationale**: Standard library; clarifications require multi-track prompt and GPX-relative speed.

**Alternatives considered**:
- Raw DOM parse — more maintenance, no benefit.

## 4. Starting point (slider + map click)

**Decision**: Canonical value = **distance along route** (meters, 0–total). Slider maps
0–100% ↔ distance. Map click uses `turf.nearestPointOnLine` on selected track line; sync both
controls to same distance (FR-007).

**Rationale**: Unambiguous on self-overlapping paths; matches clarification C.

## 5. Intro camera when user start ≠ index 0

**Decision**: Phase sequence per clarification A:
1. Camera at user start coordinates (wide/context).
2. Eased FreeCamera move to **geographic route start** (first vertex of selected track).
3. Progress animation begins at **user start** distance; ridden line and head start there.

**Rationale**: Spec clarification; geographic start is framing only, not progress origin.

## 6. Default durations

**Decision**: Main follow segment default **10s** wall-clock; intro **2s**, outro zoom **2s**,
hold **2.5s** (within spec “few seconds”). Speed slider scales all timed phases proportionally
except hold (fixed) unless UX testing says otherwise.

**Rationale**: Matches user request and spec assumptions; separable in `config.ts`.

## 7. Client-side 4K export (required path)

**Decision**: **Offline frame renderer** — resize map (or dedicated off-DOM container) to
3840×2160, step `AnimationSequencer` with fixed Δt (e.g. 1/30s), `map.triggerRepaint` +
`canvas.toBlob` per frame, encode with **`mp4-muxer` + WebCodecs** `VideoEncoder` (H.264), with
**ffmpeg.wasm** fallback if WebCodecs unavailable.

**Rationale**: Satisfies FR-012/FR-022 without server; Mapbox
[video-export debug](https://github.com/mapbox/mapbox-gl-js/blob/main/debug/video-export.html)
uses similar frame stepping. WebCodecs lighter than full ffmpeg.wasm when available.

**Alternatives considered**:
- MediaRecorder on live preview canvas — rejected: preview size ≠ 4K, realtime timing unreliable.
- Server-only export — rejected: violates required browser path.

## 8. Optional server export

**Decision**: Minimal **Node 20 + Express** service: `POST /export/jobs` accepts
`AnimationManifest` JSON + GPX file after client consent; renders with **Playwright** loading
built preview URL (`?export=1&manifest=...`) or internal render bundle; returns MP4 download
URL. Disabled when `VITE_EXPORT_API_URL` unset.

**Rationale**: Clarification B; keeps preview local; server optional for slow devices.

**Alternatives considered**:
- Lambda + headless Chrome — deferred; overkill for v1.
- Upload GPX on preview — rejected: FR-022.

## 9. Codec & format

**Decision**: **MP4** container, **H.264** video, 30 fps, 3840×2160, ~12–20 Mbps target
(adjust in implementation).

**Rationale**: Spec assumption; broad compatibility for sharing.

## 10. Accessibility

**Decision**: `matchMedia('(prefers-reduced-motion: reduce)')` → static map fit-bounds full
route, no auto-play, camera buttons disabled; colors/start still work; export still allowed
(static frame or single-frame warning in UI).

**Rationale**: FR-016, constitution Accessible Web gate.

## 11. Testing strategy

**Decision**: Vitest for pure functions (parse, progress at time t, phase boundaries); manual
`quickstart.md` for visual/camera; no E2E in P1.

**Rationale**: Constitution “useful tests only”; animation judged visually.

## Resolved NEEDS CLARIFICATION

All Technical Context items resolved above; no open NEEDS CLARIFICATION markers remain.
