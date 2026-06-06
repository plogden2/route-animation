---
description: "Task list for GPX Route Animation Preview & Export"
---

# Tasks: GPX Route Animation Preview & Export

**Input**: Design documents from `specs/001-gpx-route-animation/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Vitest unit tests included per plan.md (GPX parse, progress, phases)—not full E2E.

**Organization**: Tasks grouped by user story for independent implementation and testing.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks in same phase)
- **[USn]**: User story label for story phases only

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize Vite + TypeScript project and preview shell

- [X] T001 Create `package.json` with scripts (`dev`, `build`, `test`) and dependencies (mapbox-gl, @tmcw/togeojson, @turf/turf, vite, typescript, vitest) per plan.md
- [X] T002 Create `tsconfig.json` and `vite.config.ts` with Mapbox CSS import and `VITE_*` env support
- [X] T003 Create `index.html` preview shell with regions from `contracts/preview-ui.md` (`#map`, `#file-input`, `#track-select`, `#transport`, placeholders for later controls)
- [X] T004 Create `src/config.ts` with default durations (main 10s, intro 2s, outro 2s, hold 2.5s) and env reads for `VITE_MAPBOX_TOKEN` / `VITE_EXPORT_API_URL`
- [X] T005 [P] Create `src/main.ts` bootstrap stub that mounts map container and shows token-missing error when `VITE_MAPBOX_TOKEN` unset
- [X] T006 [P] Add `tests/fixtures/sample.gpx` minimal multi-point track and configure `vitest.config.ts` at repo root
- [X] T007 [P] Copy `.env.example` to document required vars; add `src/vite-env.d.ts` for `ImportMetaEnv`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: GPX parsing, route model, Mapbox init, and animation primitives—all stories depend on these

**⚠️ CRITICAL**: No user story work until this phase is complete

- [X] T008 Implement GPX file → `GpxFile` + `GpxTrack[]` in `src/gpx/parse.ts` with validation errors for empty/invalid files
- [X] T009 Implement `Route` builder (simplify >25k vertices, cumulative meters, segments, GeoJSON) in `src/gpx/build-route.ts`
- [X] T010 [P] Implement `src/map/map-init.ts` (Mapbox GL JS map, style, token guard, WGS84, `keyboard: false` on map per contracts)
- [X] T011 [P] Implement static route source + layer scaffolding in `src/map/route-layers.ts` (LineString source; prepare `line-gradient` slots)
- [X] T012 Implement GPX-relative position resolver in `src/animation/progress.ts` (`distanceM` → coordinate via turf.along; uniform fallback)
- [X] T013 Implement playback clock with speed multiplier in `src/animation/clock.ts`
- [X] T014 Implement `AnimationPhase` state machine skeleton in `src/animation/sequencer.ts` per data-model.md
- [X] T015 [P] Implement camera helpers (lerp, `computeCameraPosition`, FreeCamera setters) in `src/animation/camera-program.ts`
- [X] T016 Wire `src/gpx/track-select.ts` to populate `#track-select` when `tracks.length > 1`; auto-select when single track
- [X] T017 Integrate file load → parse → track select → `build-route` in `src/main.ts` with user-visible errors in UI shell

**Checkpoint**: GPX loads, track selects, route draws statically on map

---

## Phase 3: User Story 1 - Preview GPX Route Animation (Priority: P1) 🎯 MVP

**Goal**: Play full cinematic sequence (intro → follow with GPX-relative timing → outro → hold) with default styling and head on overlapping routes

**Independent Test**: Load sample GPX, press Play with defaults; observe intro at start, zoom to geographic track start, follow segment ~10s, outro fit + hold—no manual camera (quickstart.md P1)

### Implementation for User Story 1

- [X] T018 [US1] Animate ridden/unridden via `line-gradient` + `line-progress` driven by `progressM` in `src/map/route-layers.ts`
- [X] T019 [US1] Add head symbol layer toggled by default in `src/map/route-layers.ts` updating position each frame
- [X] T020 [US1] Implement intro phases (`intro_open`, `intro_zoom_to_geo_start`) in `src/animation/camera-program.ts` per clarification A (user start → geographic index 0)
- [X] T021 [US1] Implement `follow` phase camera tracking + `progressM` advance using `src/animation/progress.ts` and GPX segment timing in `src/animation/sequencer.ts`
- [X] T022 [US1] Implement `outro_zoom` and `hold` phases with `fitBounds` full route in `src/animation/camera-program.ts` and `src/animation/sequencer.ts`
- [X] T023 [US1] Connect `requestAnimationFrame` loop in `src/main.ts` tying sequencer, route-layers, and camera-program at 60 fps target
- [X] T024 [US1] Add minimal Play control in `index.html` / `src/main.ts` to start/pause sequence (full transport comes in US2)
- [X] T025 [US1] Display validation errors for <2 points and missing track selection in `src/main.ts`

**Checkpoint**: User Story 1 demonstrable end-to-end with default colors and head

---

## Phase 4: User Story 2 - Control Playback and Appearance (Priority: P2)

**Goal**: Full transport, speed, colors, head toggle, loop, synchronized start slider + map click

**Independent Test**: Change colors/speed/start, toggle head/loop, restart—each affects next run per spec acceptance scenarios (quickstart.md P2)

### Implementation for User Story 2

- [X] T026 [P] [US2] Implement transport + loop UI and wire to sequencer in `src/ui/controls.ts` (`#transport`, play/pause/restart/loop)
- [X] T027 [P] [US2] Implement speed slider (0.25×–4×) updating `speedMultiplier` on clock in `src/ui/controls.ts`
- [X] T028 [P] [US2] Implement color inputs `#color-ridden` / `#color-unridden` with immediate layer paint update in `src/ui/controls.ts`
- [X] T029 [US2] Implement head toggle wiring to route-layers visibility in `src/ui/controls.ts`
- [X] T030 [US2] Implement `#start-slider` bound to `userStart.distanceM` in `src/ui/controls.ts`
- [X] T031 [US2] Implement map click → `turf.nearestPointOnLine` in `src/map/pick-route.ts` with slider sync per contracts
- [X] T032 [US2] Ensure restart resets to initial phase state (intro from user start) in `src/animation/sequencer.ts`
- [X] T033 [US2] Add keyboard handlers (Space/R/L) in `src/ui/controls.ts` per `contracts/preview-ui.md`
- [X] T034 [US2] Apply start-point changes on next play/restart only; color changes immediate—document in code comments and verify in `src/main.ts`

**Checkpoint**: User Stories 1 and 2 both independently testable

---

## Phase 5: User Story 3 - Export Animation at 4K (Priority: P3)

**Goal**: Download 3840×2160 MP4 of one play-through; optional server export with consent

**Independent Test**: Export with non-default settings; verify 4K MP4 single cycle; server path shows confirm dialog (quickstart.md P3)

### Implementation for User Story 3

- [X] T035 [P] [US3] Implement `AnimationManifest` snapshot builder in `src/export/manifest.ts`
- [X] T036 [US3] Implement client 4K frame loop + WebCodecs/`mp4-muxer` encode with ffmpeg.wasm fallback in `src/export/client-render.ts`
- [X] T037 [US3] Implement export progress UI, single-job guard, and download link in `src/ui/export-panel.ts` (FR-020)
- [X] T038 [US3] Wire `#export-panel` in `src/main.ts` for client export path; ignore loop for export duration (FR-021)
- [X] T039 [P] [US3] Implement server API client + consent checkbox dialog in `src/export/server-client.ts` per `contracts/export-api.md`
- [X] T040 [P] [US3] Create optional `server/package.json` and `server/src/index.ts` with `POST/GET /export/jobs` stubs per contract
- [X] T041 [US3] Implement `server/src/render/` Playwright (or documented placeholder) replay hook consuming `AnimationManifest` + GPX
- [X] T042 [US3] Surface server vs client export choice in `src/ui/export-panel.ts` when `VITE_EXPORT_API_URL` is set

**Checkpoint**: Client export required path works; server path optional when configured

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Accessibility, unit tests, docs, and manual validation

- [X] T043 Implement `src/a11y/reduced-motion.ts` and integrate static `fitBounds` + disabled auto-play per FR-016
- [X] T044 [P] Add `tests/unit/gpx-parse.test.ts` for multi-track list and invalid files
- [X] T045 [P] Add `tests/unit/progress.test.ts` for distance→coordinate and uniform fallback
- [X] T046 [P] Add `tests/unit/camera-phases.test.ts` for phase transition rules
- [X] T047 Run through `specs/001-gpx-route-animation/quickstart.md` manual checklist and fix gaps
- [X] T048 [P] Update root `README.md` with install/run/export instructions aligned to quickstart

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — **blocks all user stories**
- **User Story 1 (Phase 3)**: Depends on Foundational — MVP
- **User Story 2 (Phase 4)**: Depends on Foundational + US1 sequencer/map integration
- **User Story 3 (Phase 5)**: Depends on US1 + US2 (manifest needs full settings UI)
- **Polish (Phase 6)**: Depends on desired stories complete (US1 minimum for reduced motion; US3 for export tests)

### User Story Dependencies

```text
Foundational → US1 (P1 MVP) → US2 (controls) → US3 (export)
```

US2 can start after US1 `sequencer` and `route-layers` exist. US3 requires manifest of all settings from US2.

### Within Each User Story

- Models/parsers before animation integration
- Map layers before camera follow
- Sequencer before export manifest snapshot
- Client export before server export wrapper

### Parallel Opportunities

- **Phase 1**: T005, T006, T007 in parallel after T001–T004
- **Phase 2**: T010 + T011 parallel; T015 parallel with T012–T014
- **Phase 4**: T026, T027, T028 parallel
- **Phase 5**: T035 + T039 parallel; T040 + T041 parallel
- **Phase 6**: T044, T045, T046, T048 parallel

---

## Parallel Example: User Story 1

```bash
# After T017 checkpoint, parallelize layer vs camera work:
# T018 ridden/unridden line-gradient in src/map/route-layers.ts
# T020 intro camera phases in src/animation/camera-program.ts
# Then sequential: T021 follow, T022 outro, T023 RAF integration
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (**critical**)
3. Complete Phase 3: User Story 1
4. **STOP and VALIDATE**: quickstart.md P1 independent test
5. Demo/share MVP preview URL

### Incremental Delivery

1. Setup + Foundational → route loads on map
2. US1 → cinematic preview (MVP)
3. US2 → full controls + keyboard
4. US3 → 4K client export (+ optional server)
5. Polish → a11y + unit tests + docs

### Suggested MVP Scope

**User Story 1 only** (Phases 1–3, tasks T001–T025): delivers core GPX → Mapbox animation value without export or full control panel.

---

## Notes

- Total tasks: **48** (T001–T048)
- US1: **8** tasks | US2: **9** tasks | US3: **8** tasks
- Each task includes target file path(s) for LLM execution
- Server folder is optional for MVP; T040–T041 may be deferred if shipping client-only first
