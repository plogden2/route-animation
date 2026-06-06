# Feature Specification: GPX Route Animation Preview & Export

**Feature Branch**: `001-gpx-route-animation`

**Created**: 2026-06-04

**Status**: Draft

**Input**: User description: "Create a new project for rendering route animations from GPX files. Interactive map preview with playback controls, camera choreography tied to GPX speed (compressed to default 10s duration), styling controls, optional route head, adjustable start point, and 4K export with current settings. Uses Mapbox GL JS and an HTML preview page."

## Clarifications

### Session 2026-06-04

- Q: When the user sets a starting point partway along the GPX, what should the intro camera do after opening at that point? → A: Open at the user’s starting point, zoom to the geographic beginning of the GPX track (index 0), then animate route progress forward from the user’s starting point (not from index 0).
- Q: If loop is on in the preview, what should a 4K export capture? → A: One complete play-through (intro through outro hold); loop applies to preview only and is ignored for export duration.
- Q: How should the app choose which route to animate when a GPX file has multiple tracks? → A: Always prompt the user to choose a track before preview or export.
- Q: How should users adjust where playback begins along the route? → A: Slider (0–100% along track) and click-on-route on the map, kept synchronized.
- Q: Must GPX files and export rendering stay entirely in the browser, or can data be sent to a server? → A: Preview runs browser-only (GPX not uploaded); 4K export MAY use an optional server render API when available, with a client-side export path as fallback or primary per planning.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Preview a GPX Route Animation (Priority: P1)

A user loads a GPX file into the preview page and watches a smooth, cinematic animation of
their route on an interactive map. The experience opens at the chosen starting point, zooms
in to the route start, follows the moving position along the path at a pace derived from
GPX speed data (compressed to a short default duration), then zooms out so the full
completed route fills the view and holds briefly.

**Why this priority**: Delivers the core product value—seeing a GPX route come alive with
guided camera motion—without requiring export or advanced styling.

**Independent Test**: Load a valid multi-point GPX file, press play with defaults, and
observe the full intro → follow → outro sequence completing without manual camera
adjustment.

**Acceptance Scenarios**:

1. **Given** a valid GPX file with one or more tracks, **When** the user loads the file,
   **Then** they are prompted to choose a track (if multiple exist) before preview;
   **When** they start playback, **Then** the ridden portion advances smoothly from the
   configured starting point to the end of the selected track.
2. **Given** playback has not started and the user has set a starting point (including
   mid-route), **When** the user starts the animation, **Then** the view opens at that
   starting point, transitions smoothly to a close view at the geographic route start
   (first GPX track point), then route progress advances from the user’s starting point
   while the camera follows the current position.
3. **Given** the animation reaches the route end, **When** the outro runs, **Then** the
   camera smoothly zooms out until the full route fits the viewport and remains visible
   for a brief hold period before playback ends or loops (per loop setting).
4. **Given** a GPX track where the path crosses itself, **When** optional route head is
   enabled, **Then** a distinct head indicator shows the current position so overlaps are
   unambiguous.

---

### User Story 2 - Control Playback and Appearance (Priority: P2)

A user fine-tunes how the animation looks and behaves using on-screen controls: transport
(play, pause, restart, loop), animation speed, ridden vs unridden route colors, optional
route head, and starting point along the track.

**Why this priority**: Makes the preview useful for iteration and personal branding before
export; builds on P1 playback without requiring video export.

**Independent Test**: Load a GPX file, change colors and speed, set a non-default start
point, toggle head and loop, restart playback, and verify each setting affects the next
run as specified.

**Acceptance Scenarios**:

1. **Given** animation is playing, **When** the user presses pause, **Then** playback and
   camera motion stop; **When** the user presses play, **Then** playback resumes from the
   paused position.
2. **Given** any playback state, **When** the user presses restart, **Then** playback
   resets to the configured starting point and begins from the intro sequence (or from
   start position if intro is skipped by restart semantics—restart MUST return to initial
   animation state).
3. **Given** loop is enabled, **When** the animation completes, **Then** it begins again
   from the starting point without requiring manual action.
4. **Given** the speed control, **When** the user adjusts the slider, **Then** the wall-
   clock duration of the main route segment changes proportionally (faster slider = shorter
   total time) while relative timing along the path still reflects GPX speed ratios.
5. **Given** color selectors, **When** the user changes ridden and unridden colors,
   **Then** the map route display updates immediately for the next and current frame as
   applicable.
6. **Given** starting point adjustment, **When** the user moves the slider or clicks a
   point on the route on the map, **Then** both controls reflect the same position and
   playback begins at that point on the next play/restart.
7. **Given** route head is disabled, **When** playback runs, **Then** no head marker is
   shown; **When** enabled, **Then** the head is visible and follows the current position.

---

### User Story 3 - Export Animation at 4K (Priority: P3)

A user exports the current preview configuration as a high-resolution (4K) video file
suitable for sharing, reflecting all selected settings (colors, speed, start point, head,
and camera choreography) for a single complete play-through.

**Why this priority**: Export is a deliverable output but depends on stable preview and
control behavior from P1 and P2.

**Independent Test**: Configure non-default colors and speed, run export, and verify the
downloaded file is 4K resolution and visually matches preview settings for the same GPX.

**Acceptance Scenarios**:

1. **Given** a configured preview (GPX loaded, track selected, settings chosen), **When**
   the user initiates export, **Then** the system produces a downloadable video at
   3840×2160 resolution.
2. **Given** export in progress, **When** the user views status, **Then** they receive
   clear feedback that export is running, whether it is local or server-based, and when it
   completes or fails.
3. **Given** server export is available, **When** the user chooses server export, **Then**
   they see what data will be sent and must confirm before upload proceeds.
4. **Given** a completed export, **When** the user plays the file, **Then** the video
   includes the same intro, follow, and outro camera behavior and route styling as one
   preview cycle for that configuration (not multiple loops).
5. **Given** loop is enabled in the preview, **When** the user exports, **Then** the
   exported video still contains exactly one intro → follow → outro → hold sequence.
6. **Given** invalid or missing GPX data, **When** the user attempts export, **Then** the
   system prevents export and explains what is missing.

---

### Edge Cases

- GPX file missing track points or with only one point: show a clear error; no playback.
- GPX with multiple tracks: user MUST select a track before preview or export; changing
  selection reloads the route and resets playback settings that depend on track geometry.
- GPX with a single track: proceed without an extra selection step (track is implicit).
- GPX without timestamps or speed: fall back to uniform motion along path length for
  position timing (documented in assumptions).
- Extremely long or dense GPX: animation remains smooth; default wall-clock duration still
  targets approximately 10 seconds for the main segment unless user changes speed.
- Self-overlapping or figure-eight routes: head marker (when enabled) disambiguates current
  position.
- User starting point differs from geographic route start: intro still opens at user start
  and zooms to index 0; ridden segment and head begin at user start, not at file beginning.
- User changes settings during playback: behavior is predictable (either applies on next
  restart or immediately for visual-only settings—color changes apply immediately; start
  point applies on next play/restart).
- Click on route near a self-overlap: starting point snaps to the nearest point on the
  selected track to the click location.
- `prefers-reduced-motion`: offer static full-route view and disable or minimize camera
  motion and auto-play; essential controls remain usable.
- Export while preview is playing: export uses settings at export start; concurrent
  behavior is defined (export may pause preview or block duplicate export—see FR-020).
- Loop enabled during export: export records one cycle only; preview may continue looping
  separately after export completes.
- Server export unavailable or declined: user can still export via browser-based path, or
  receives a clear error if browser export cannot complete.
- Server export selected: user confirms transmission; failed server job does not delete
  local GPX or preview state.
- Network or map service unavailable: preview shows actionable error without breaking the
  page shell.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST accept GPX files, list all tracks when a file contains more than
  one, and require the user to select a track before preview or export; the selected track
  supplies route geometry for map display.
- **FR-002**: System MUST provide an HTML preview page that renders the route on an
  interactive map and plays the route animation.
- **FR-003**: System MUST animate route progress so ridden vs unridden segments are
  visually distinct using user-configurable colors.
- **FR-004**: System MUST default the main route animation segment to approximately
  10 seconds wall-clock duration while preserving relative speed variation from GPX data
  (faster GPX segments advance faster along the path than slower segments).
- **FR-005**: System MUST provide play, pause, restart, and loop controls for preview
  playback.
- **FR-006**: System MUST provide a speed slider that scales total animation duration
  without flattening relative GPX-speed-based timing along the route.
- **FR-007**: System MUST allow the user to set a starting point anywhere along the selected
  track via a synchronized slider (0–100% of track length) and click-on-route on the map;
  route progress and restart honor that origin for the follow phase (geographic route start
  for intro camera remains the first point of the selected track).
- **FR-008**: System MUST support an optional route head indicator that marks the current
  position and can be toggled on or off.
- **FR-009**: System MUST execute this camera and progress sequence for each full play:
  (1) open at the user-configured starting point on the map, (2) smooth zoom to the
  geographic route start (first point of the GPX track), (3) begin route progress at the
  user’s starting point (not at index 0 when they differ) and smoothly follow the current
  position during the main segment, (4) smooth zoom out until the full route fits the
  viewport, (5) hold full-route view for a few seconds.
- **FR-010**: All camera transitions and route motion MUST be smooth (no abrupt jumps
  between frames during normal playback).
- **FR-011**: System MUST use Mapbox GL JS for map rendering per project directive.
- **FR-012**: System MUST allow export of the animation reflecting current preview settings
  as a video file at 3840×2160 (4K UHD) resolution via a browser-based render path and MAY
  offer an optional server render API when configured.
- **FR-022**: GPX files MUST NOT be uploaded for preview; preview parsing and playback
  MUST run client-side only.
- **FR-023**: If server-side export is offered, the system MUST disclose data transmission
  before upload and require explicit user confirmation; users MUST be able to export
  without using the server path.
- **FR-013**: Export MUST include the same route styling, head visibility, speed scaling,
  starting point, and camera choreography as the active preview configuration at export
  start, rendered as a single play-through (intro through outro hold).
- **FR-021**: Export MUST NOT repeat the animation based on the preview loop setting; loop
  is preview-only.
- **FR-014**: System MUST validate GPX input and display user-friendly errors for unusable
  files.
- **FR-015**: System MUST support keyboard operation for primary transport controls (play,
  pause, restart where applicable).
- **FR-016**: System MUST respect `prefers-reduced-motion` by reducing or disabling
  automatic camera motion and auto-play while still allowing access to route view and
  essential settings.
- **FR-017**: Color changes MUST be visible in the preview without requiring a full page
  reload.
- **FR-018**: Loop, when enabled, MUST restart the full animation sequence from the
  configured starting point after the outro hold completes.
- **FR-019**: On restart, the animation MUST return to the initial sequence state (starting
  point view and intro camera path as on first play).
- **FR-020**: System MUST prevent overlapping export jobs and communicate export progress
  and completion or failure to the user.

### Key Entities

- **GPX File**: Uploaded activity file; may contain one or more tracks.
- **GPX Track**: User-selected segment within a file; contains track points, optional
  timestamps, elevation, and speed or time deltas used for relative motion timing.
- **Route**: Ordered path geometry derived from the GPX track, with cumulative distance and
  time/speed attributes for interpolation.
- **Playback State**: Current position along route, play/pause, loop flag, speed
  multiplier, and wall-clock mapping for the active run.
- **Appearance Settings**: Ridden color, unridden color, head enabled flag, starting point
  along route (slider percentage and map click position kept in sync).
- **User Starting Point**: Position along the route where ridden progress begins; independent
  of geographic route start (index 0) used for intro camera framing.
- **Geographic Route Start**: First point of the GPX track (index 0); intro camera zoom
  target, not necessarily where ridden progress begins.
- **Camera Program**: Open at user starting point, intro zoom to geographic route start,
  follow mode tied to current position from user start through route end, outro zoom-to-fit,
  and hold duration.
- **Export Job**: Request to render one play-through at 4K with a snapshot of settings;
  render path is browser-based or server API (user-selected when server is available);
  status (queued, running, complete, failed).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user with a typical recreational GPX (single activity, under 500k points
  after simplification if applied) can load the file and complete one full preview play-
  through (intro, follow, outro, hold) in under 30 seconds of wall-clock wait excluding
  file upload time.
- **SC-002**: On reference desktop hardware, preview playback maintains perceptually smooth
  motion (no visible stutter during follow phase) for GPX files up to 8 hours of recorded
  activity compressed to the default ~10s main segment.
- **SC-003**: 95% of users in a moderated usability check can identify current position on
  a self-overlapping route when the head indicator is enabled.
- **SC-004**: Exported video resolution is 3840×2160, contains exactly one play-through,
  and visually matches preview settings (colors, head on/off, speed, start point) when
  compared to a single preview cycle for the same GPX (loop setting excluded).
- **SC-005**: Users can operate play, pause, and restart from the keyboard without a
  pointing device.
- **SC-006**: With `prefers-reduced-motion` enabled, users see the full route without
  forced camera animation and can still change colors and starting point.

## Assumptions

- Users provide their own GPX files via local file selection (drag-and-drop or file picker).
- Map display uses Mapbox GL JS; users supply a valid Mapbox access token via project
  configuration (not end-user account management in v1).
- Default main animation duration is ~10 seconds; intro, outro, and hold add additional
  time outside that default unless speed slider changes overall pacing.
- "Hold for a few seconds" at outro means approximately 2–3 seconds unless tuned in
  planning.
- When GPX lacks time or speed data, position advances uniformly by distance along the
  track for that file.
- 4K export delivers a standard video file (e.g., MP4) at 3840×2160; exact codec is an
  implementation choice made during planning.
- Single selected track per session is sufficient for v1 (no multi-file playlist); files
  with multiple tracks require explicit user selection before preview.
- Preview and GPX parsing run entirely in the browser; GPX files are not uploaded for
  preview.
- 4K export MAY use an optional server render API when configured; a browser-based export
  path MUST remain available so users can export without sending GPX to a server (exact
  fallback strategy decided in planning).
- When server export is used, the user MUST be informed before GPX or render payload is
  transmitted; export MUST not proceed without explicit confirmation.
- Preview loop does not extend export length; export always ends after one outro hold.
