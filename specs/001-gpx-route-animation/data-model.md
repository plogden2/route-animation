# Data Model: GPX Route Animation

**Date**: 2026-06-04 | **Spec**: [spec.md](./spec.md)

## Overview

All state lives in the browser session unless the user opts into server export (sends
`AnimationManifest` + GPX). Coordinates are **WGS84** ([lng, lat]) throughout.

## Entities

### GpxFile

| Field | Type | Notes |
|-------|------|-------|
| `name` | string | Filename for display |
| `raw` | ArrayBuffer | Kept in memory only; never sent on preview |
| `tracks` | GpxTrack[] | Parsed `<trk>` list |

**Validation**: Reject if zero tracks or any selected track has <2 points.

### GpxTrack

| Field | Type | Notes |
|-------|------|-------|
| `id` | string | Stable index or trk name |
| `name` | string | `<name>` or "Track N" |
| `pointCount` | number | Before simplification |
| `route` | Route \| null | Built after selection |

### Route

| Field | Type | Notes |
|-------|------|-------|
| `coordinates` | [number, number][] | Simplified LineString vertices |
| `cumulativeMeters` | number[] | Same length as coordinates; index 0 = 0 |
| `totalMeters` | number | |
| `segments` | RouteSegment[] | Timing spans for progress engine |
| `geojson` | GeoJSON.LineString | For Mapbox source |

**RouteSegment** (for GPX-relative timing):

| Field | Type | Notes |
|-------|------|-------|
| `startM` | number | |
| `endM` | number | |
| `durationS` | number | From GPX timestamps; if missing, proportional to length only |

### UserStartingPoint

| Field | Type | Notes |
|-------|------|-------|
| `distanceM` | number | 0 … `route.totalMeters` |
| `percent` | number | Derived; drives slider (0–100) |

**Rules**: Changing track resets `distanceM` to 0. Slider and map click both write
`distanceM` via `nearestPointOnLine`.

### GeographicRouteStart

Not stored separately: always `route.coordinates[0]` (first point of **selected** track).

### AppearanceSettings

| Field | Type | Default |
|-------|------|---------|
| `riddenColor` | string (CSS) | `#00d4aa` |
| `unriddenColor` | string (CSS) | `#667085` |
| `headEnabled` | boolean | `true` |
| `userStart` | UserStartingPoint | `{ distanceM: 0 }` |

### PlaybackState

| Field | Type | Notes |
|-------|------|-------|
| `phase` | AnimationPhase | See state machine |
| `playing` | boolean | |
| `paused` | boolean | |
| `loop` | boolean | Preview only |
| `speedMultiplier` | number | 1.0 = default durations |
| `progressM` | number | Current head position along route |
| `phaseStartedAt` | number | performance.now() ms |
| `phaseProgress` | number | 0–1 within phase |

### AnimationPhase (enum)

```
idle | intro_open | intro_zoom_to_geo_start | follow | outro_zoom | hold | complete
```

**Transitions** (simplified):

- `play` from idle/complete → `intro_open` (camera at user start)
- `intro_open` (timeout) → `intro_zoom_to_geo_start`
- `intro_zoom_to_geo_start` (timeout) → `follow` (set `progressM = userStart.distanceM`)
- `follow` (`progressM` ≥ end) → `outro_zoom`
- `outro_zoom` (timeout) → `hold`
- `hold` (timeout) → `complete` or `intro_open` if loop

### CameraProgram

Derived from phase + route geometry; not persisted separately. Parameters in `config.ts`:
altitude, pitch, bearing smoothing factor.

### ExportJob

| Field | Type | Notes |
|-------|------|-------|
| `id` | string | UUID |
| `path` | `'client' \| 'server'` | |
| `status` | `'queued' \| 'running' \| 'done' \| 'error'` | |
| `progress` | number | 0–100 |
| `manifest` | AnimationManifest | Immutable snapshot at start |
| `downloadUrl` | string \| null | blob: or server URL |
| `error` | string \| null | |

### AnimationManifest

Snapshot for export (client or server); JSON-serializable.

| Field | Type |
|-------|------|
| `version` | 1 |
| `appearance` | AppearanceSettings |
| `playback` | `{ speedMultiplier, userStartM }` |
| `route` | GeoJSON LineString + `totalMeters` + segments |
| `camera` | `{ introS, mainS, outroS, holdS }` scaled |
| `map` | `{ styleUrl, token? }` — server uses env token |
| `resolution` | `{ width: 3840, height: 2160 }` |
| `fps` | 30 |

**Note**: Server path includes GPX bytes only after user confirmation (FR-023).

## State transition diagram (playback)

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> intro_open: play
  intro_open --> intro_zoom: timer
  intro_zoom --> follow: timer
  follow --> outro: progress at end
  outro --> hold: timer
  hold --> complete: timer
  hold --> intro_open: loop enabled
  complete --> intro_open: play / loop
  follow --> follow: pause off
  intro_open --> idle: restart
```

## Validation rules

| Rule | Error |
|------|-------|
| No file selected | "Select a GPX file" |
| Track not selected (multi-trk) | "Select a track" |
| <2 points | "Track has insufficient points" |
| Export while job running | Block + message (FR-020) |
| Server export without confirm | Dialog blocks upload |
