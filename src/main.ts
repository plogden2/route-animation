import './styles.css';
import { createClock, resetClock } from './animation/clock';
import { updateCameraForPhase } from './animation/camera-program';
import { CameraSmoother } from './animation/camera-smooth';
import { distanceAfterElapsed } from './animation/progress';
import { createPlaybackState, updateSequencer } from './animation/sequencer';
import { applyReducedMotionNote, prefersReducedMotion } from './a11y/reduced-motion';
import { DEFAULT_APPEARANCE, EXPORT_FPS, phaseDurations } from './config';
import { buildRouteForTrack } from './gpx/build-route';
import { GpxParseError, parseGpxFile } from './gpx/parse';
import { populateTrackSelect } from './gpx/track-select';
import { createMap, showTokenError } from './map/map-init';
import { DEFAULT_MAP_STYLE, normalizeMapStyleUrl } from './map/map-style';
import { applyTerrain } from './map/terrain';
import { RouteLayers } from './map/route-layers';
import {
  applyStartView,
  bindStartViewPan,
  viewsEqual,
  waitForStartViewAfterFit,
} from './map/start-view';
import type { AppearanceSettings, GpxFile, GpxTrack, Route, StartView, AnimationPhase } from './types';
import {
  doRestart,
  togglePlayPause,
  wireControls,
  wireKeyboard,
  wireStartViewZoom,
} from './ui/controls';
import { applyProfileSettings } from './profiles/settings';
import { loadProfileStore } from './profiles/store';
import { installDevExportTest } from './export/dev-test';
import { isExportRunning, wireExportPanel } from './ui/export-panel';
import { wireMapStyle } from './ui/map-style';
import { wireProfilesPanel } from './ui/profiles-panel';
import mapboxgl from 'mapbox-gl';

const mapEl = document.getElementById('map')!;
const fileInput = document.getElementById('file-input') as HTMLInputElement;
const dropZone = document.getElementById('drop-zone')!;
const trackSection = document.getElementById('track-section')!;
const trackSelect = document.getElementById('track-select') as HTMLSelectElement;
const errorEl = document.getElementById('error-message')!;
const startZoomSlider = document.getElementById('start-zoom-slider') as HTMLInputElement;
const startZoomLabel = document.getElementById('start-zoom-label')!;
const routeLoadingEl = document.getElementById('route-loading')!;
const routeLoadingText = document.getElementById('route-loading-text')!;

let routeLoadingCount = 0;

let gpxFile: GpxFile | null = null;
let selectedTrack: GpxTrack | null = null;
let route: Route | null = null;

const appearance: AppearanceSettings = {
  ...DEFAULT_APPEARANCE,
  startView: { ...DEFAULT_APPEARANCE.startView },
};

const playback = createPlaybackState();
const clock = createClock();

let profileStore = loadProfileStore();
let mapStyleUrl = DEFAULT_MAP_STYLE;
const initialProfile = profileStore.profiles[profileStore.activeProfileId];
if (initialProfile) {
  mapStyleUrl = applyProfileSettings(appearance, playback, initialProfile.settings);
}

let mapInstance: mapboxgl.Map | null = null;
let routeLayers: RouteLayers | null = null;
let lastCameraPhase = '';
let lastTickMs = 0;
const cameraSmoother = new CameraSmoother();
const exportCameraSmoother = new CameraSmoother();
let lastExportPhase = '';
let exportRenderFps = EXPORT_FPS;
let unbindStartView: (() => void) | null = null;

function cameraSmoothContext(dt: number) {
  return {
    smoother: cameraSmoother,
    dt,
    damping: appearance.cameraDamping,
    rotationLimitDegPerSec: appearance.rotationLimit,
    phaseSpeed: playback.phaseSpeed,
  };
}

function canEditStartView(): boolean {
  if (isExportRunning()) return false;
  return playback.phase === 'idle' || playback.phase === 'complete';
}

function syncStartViewUi(view: StartView): void {
  startZoomSlider.value = String(view.zoom);
  startZoomLabel.textContent = view.zoom.toFixed(1);
}

function setStartView(view: StartView, applyToMap = true): void {
  const unchanged = viewsEqual(appearance.startView, view);
  appearance.startView = view;
  syncStartViewUi(view);
  if (applyToMap && !unchanged && canEditStartView() && mapInstance) {
    applyStartView(mapInstance, view);
  }
  if (route && playback.phase === 'idle') {
    routeLayers?.setAppearance(appearance, route, 0);
  }
}

function showError(msg: string | null): void {
  if (msg) {
    errorEl.textContent = msg;
    errorEl.hidden = false;
  } else {
    errorEl.hidden = true;
    errorEl.textContent = '';
  }
}

function setRouteLoading(active: boolean, message = 'Loading route…'): void {
  if (active) {
    routeLoadingCount++;
    routeLoadingText.textContent = message;
    routeLoadingEl.hidden = false;
    routeLoadingEl.setAttribute('aria-busy', 'true');
    fileInput.disabled = true;
    trackSelect.disabled = true;
  } else {
    routeLoadingCount = Math.max(0, routeLoadingCount - 1);
    if (routeLoadingCount === 0) {
      routeLoadingEl.hidden = true;
      routeLoadingEl.setAttribute('aria-busy', 'false');
      fileInput.disabled = false;
      trackSelect.disabled = false;
    }
  }
}

/** Let the loading overlay paint before blocking the main thread. */
function yieldToUi(): Promise<void> {
  return new Promise((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  });
}

async function loadGpx(file: File): Promise<void> {
  showError(null);
  setRouteLoading(true, 'Reading GPX file…');
  await yieldToUi();
  try {
    gpxFile = await parseGpxFile(file);
    populateTrackSelect(trackSelect, trackSection, gpxFile.tracks, (trackId) => {
      void selectTrack(trackId);
    });
    if (gpxFile.tracks.length === 1) {
      routeLoadingText.textContent = 'Building route…';
      await yieldToUi();
      await selectTrack(gpxFile.tracks[0].id);
    } else {
      setRouteLoading(false);
    }
  } catch (e) {
    gpxFile = null;
    selectedTrack = null;
    route = null;
    setRouteLoading(false);
    showError(e instanceof GpxParseError ? e.message : 'Failed to load GPX');
  }
}

async function selectTrack(trackId: string): Promise<void> {
  if (!gpxFile) return;
  const track = gpxFile.tracks.find((t) => t.id === trackId);
  if (!track) {
    setRouteLoading(false);
    showError('Select a track');
    return;
  }
  if (routeLoadingCount === 0) {
    setRouteLoading(true, 'Building route…');
  } else {
    routeLoadingText.textContent = 'Building route…';
  }
  await yieldToUi();
  try {
    selectedTrack = buildRouteForTrack(gpxFile.raw, track);
    route = selectedTrack.route;
    if (!route || route.coordinates.length < 2) {
      showError('Track has insufficient points');
      return;
    }
    showError(null);
    playback.progressM = 0;
    stopPlayback();
    routeLayers?.setRoute(route);
    routeLayers?.setAppearance(appearance, route, 0);
    routeLayers?.fitRoute(route);
    if (mapInstance) {
      waitForStartViewAfterFit(mapInstance, (view) => setStartView(view));
    }
  } catch (e) {
    showError(e instanceof Error ? e.message : 'Failed to build route from track');
  } finally {
    setRouteLoading(false);
  }
}

function stopPlayback(): void {
  playback.phase = 'idle';
  playback.playing = false;
  playback.paused = true;
  playback.progressM = 0;
  resetClock(clock);
}

function tick(now: number): void {
  requestAnimationFrame(tick);
  if (!route || !routeLayers) return;

  if (isExportRunning()) return;

  if (prefersReducedMotion()) return;

  const dt = lastTickMs > 0 ? Math.min(0.05, (now - lastTickMs) / 1000) : 1 / 60;
  lastTickMs = now;

  if (
    playback.playing &&
    !playback.paused &&
    playback.phase !== 'idle' &&
    playback.phase !== 'complete'
  ) {
    const update = updateSequencer(playback, clock, route, now);
    routeLayers.updateProgress(appearance, route, update.progressM);

    if (lastCameraPhase !== update.phase) {
      lastCameraPhase = update.phase;
    }
    if (mapInstance && update.phase !== 'idle') {
      const smooth =
        update.phase === 'follow' ? cameraSmoothContext(dt) : undefined;
      updateCameraForPhase(
        mapInstance,
        {
          phase: update.phase,
          phaseProgress: update.phaseProgress,
          route,
          startView: appearance.startView,
          progressM: update.progressM,
          followZoom: appearance.followZoom,
          followTilt: appearance.followTilt,
          rotationAngleLimitEnabled: appearance.rotationAngleLimitEnabled,
          rotationAngleMin: appearance.rotationAngleMin,
          rotationAngleMax: appearance.rotationAngleMax,
        },
        smooth,
      );
    }
  } else if (playback.phase === 'idle' && route) {
    routeLayers.setAppearance(appearance, route, 0);
  }
}

/** Wait until Mapbox finishes loading tiles for the current view. */
function waitForMapIdle(map: mapboxgl.Map, timeoutMs = 15000): Promise<void> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    };
    const timer = window.setTimeout(finish, timeoutMs);
    map.once('idle', finish);
    map.triggerRepaint();
  });
}

/** Wait for repainted frame(s) after camera moves. */
function waitForRenderFrame(
  map: mapboxgl.Map,
  timeoutMs = 8000,
  renderCount = 1,
): Promise<void> {
  return new Promise((resolve) => {
    let settled = false;
    let remaining = renderCount;
    const finish = () => {
      if (settled) return;
      settled = true;
      map.off('render', onRender);
      clearTimeout(timer);
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    };
    const onRender = () => {
      remaining -= 1;
      if (remaining <= 0) finish();
    };
    const timer = window.setTimeout(finish, timeoutMs);
    map.on('render', onRender);
    map.triggerRepaint();
  });
}

function waitForExportFrame(
  map: mapboxgl.Map,
  phase: AnimationPhase,
  phaseChanged: boolean,
): Promise<void> {
  const animatedZoom =
    phase === 'intro_zoom_to_geo_start' || phase === 'outro_zoom';
  const staticWide =
    phaseChanged && (phase === 'intro_open' || phase === 'hold');
  if (animatedZoom || staticWide) return waitForMapIdle(map);
  return waitForRenderFrame(map, 8000, 2);
}

function exportCameraInput(
  phase: AnimationPhase,
  phaseProgress: number,
  progressM: number,
) {
  return {
    phase,
    phaseProgress,
    route: route!,
    startView: appearance.startView,
    progressM,
    followZoom: appearance.followZoom,
    followTilt: appearance.followTilt,
    rotationAngleLimitEnabled: appearance.rotationAngleLimitEnabled,
    rotationAngleMin: appearance.rotationAngleMin,
    rotationAngleMax: appearance.rotationAngleMax,
  };
}

async function prepareForExport(): Promise<void> {
  stopPlayback();
  lastExportPhase = '';
  if (!mapInstance || !route || !routeLayers) return;

  routeLayers.updateProgress(appearance, route, 0);
  applyStartView(mapInstance, appearance.startView);
  await waitForMapIdle(mapInstance);

  updateCameraForPhase(mapInstance, exportCameraInput('intro_zoom_to_geo_start', 1, 0));
  await waitForMapIdle(mapInstance);

  updateCameraForPhase(mapInstance, exportCameraInput('hold', 1, route.totalMeters));
  await waitForMapIdle(mapInstance);

  applyStartView(mapInstance, appearance.startView);
  await waitForMapIdle(mapInstance);
}

function renderExportFrame(frameIndex: number, totalFrames: number): Promise<void> {
  return new Promise((resolve) => {
    if (!route || !routeLayers) {
      resolve();
      return;
    }
    if (frameIndex === 0) {
      lastExportPhase = '';
      if (mapInstance) {
        exportCameraSmoother.reset({
          center: [mapInstance.getCenter().lng, mapInstance.getCenter().lat],
          zoom: mapInstance.getZoom(),
          bearing: mapInstance.getBearing(),
          pitch: mapInstance.getPitch(),
        });
      }
    }
    const d = phaseDurations(playback.phaseSpeed);
    const totalS = d.introOpenS + d.introZoomS + d.mainFollowS + d.outroZoomS + d.holdS;
    const t = (frameIndex / totalFrames) * totalS;

    let phase = playback.phase;
    let progressM = 0;
    let phaseProgress = 0;

    if (t < d.introOpenS) {
      phase = 'intro_open';
      phaseProgress = t / d.introOpenS;
    } else if (t < d.introOpenS + d.introZoomS) {
      phase = 'intro_zoom_to_geo_start';
      phaseProgress = (t - d.introOpenS) / d.introZoomS;
    } else if (t < d.introOpenS + d.introZoomS + d.mainFollowS) {
      phase = 'follow';
      const elapsed = t - d.introOpenS - d.introZoomS;
      progressM = distanceAfterElapsed(route, 0, elapsed, d.mainFollowS);
      phaseProgress = elapsed / d.mainFollowS;
    } else if (t < d.introOpenS + d.introZoomS + d.mainFollowS + d.outroZoomS) {
      phase = 'outro_zoom';
      progressM = route.totalMeters;
      phaseProgress = (t - d.introOpenS - d.introZoomS - d.mainFollowS) / d.outroZoomS;
    } else {
      phase = 'hold';
      progressM = route.totalMeters;
      phaseProgress = 1;
    }

    routeLayers.updateProgress(appearance, route, progressM);
    if (mapInstance) {
      const phaseChanged = phase !== lastExportPhase;
      if (phaseChanged) {
        lastExportPhase = phase;
        if (phase !== 'follow') {
          exportCameraSmoother.reset({
            center: [mapInstance.getCenter().lng, mapInstance.getCenter().lat],
            zoom: mapInstance.getZoom(),
            bearing: mapInstance.getBearing(),
            pitch: mapInstance.getPitch(),
          });
        }
      }
      const exportDt = 1 / exportRenderFps;
      const smooth =
        phase === 'follow'
          ? {
              smoother: exportCameraSmoother,
              dt: exportDt,
              damping: appearance.cameraDamping,
              rotationLimitDegPerSec: appearance.rotationLimit,
              phaseSpeed: playback.phaseSpeed,
            }
          : undefined;
      updateCameraForPhase(
        mapInstance,
        {
          phase,
          phaseProgress,
          route,
          startView: appearance.startView,
          progressM,
          followZoom: appearance.followZoom,
          followTilt: appearance.followTilt,
          rotationAngleLimitEnabled: appearance.rotationAngleLimitEnabled,
          rotationAngleMin: appearance.rotationAngleMin,
          rotationAngleMax: appearance.rotationAngleMax,
        },
        smooth,
      );
      void waitForExportFrame(mapInstance, phase, phaseChanged).then(resolve);
    } else {
      resolve();
    }
  });
}

function applyMapStyle(
  url: string,
  onDone?: (error?: string) => void,
  force = false,
): void {
  if (!mapInstance) {
    onDone?.('Map not ready');
    return;
  }

  const normalized = normalizeMapStyleUrl(url) ?? url;
  if (!force && normalized === mapStyleUrl) {
    onDone?.();
    return;
  }

  const center = mapInstance.getCenter();
  const zoom = mapInstance.getZoom();
  const bearing = mapInstance.getBearing();
  const pitch = mapInstance.getPitch();

  let settled = false;
  const finish = (error?: string) => {
    if (settled) return;
    settled = true;
    mapInstance!.off('error', onError);
    onDone?.(error);
  };

  const onError = (event: mapboxgl.ErrorEvent) => {
    const msg = event.error?.message ?? '';
    if (msg.toLowerCase().includes('style') || msg.includes('404')) {
      finish(msg || 'Failed to load Mapbox style');
    }
  };

  mapInstance.on('error', onError);
  mapInstance.once('style.load', () => {
    mapStyleUrl = normalized;
    mapInstance!.jumpTo({ center, zoom, bearing, pitch });
    applyTerrain(mapInstance!, appearance.terrainEnabled, appearance.terrainExaggeration);
    routeLayers?.reinstallAfterStyleLoad(route, appearance, playback.progressM);
    if (unbindStartView) {
      unbindStartView();
      unbindStartView = bindStartViewPan(
        mapInstance!,
        canEditStartView,
        (view) => setStartView(view, false),
        (view) => setStartView(view, true),
      );
    }
    finish();
  });

  try {
    mapInstance.setStyle(normalized);
  } catch (e) {
    finish(e instanceof Error ? e.message : 'Failed to load style');
  }
}

function bootstrap(): void {
  const map = createMap(mapEl, mapStyleUrl);
  if (!map) {
    showTokenError(mapEl);
    return;
  }
  mapInstance = map;

  map.on('load', () => {
    applyTerrain(map, appearance.terrainEnabled, appearance.terrainExaggeration);
    routeLayers = new RouteLayers(map);
    if (prefersReducedMotion() && route) {
      routeLayers.fitRoute(route);
    }
    unbindStartView = bindStartViewPan(
      map,
      canEditStartView,
      (view) => setStartView(view, false),
      (view) => setStartView(view, true),
    );
  });

  const ctx = {
    playback,
    clock,
    appearance,
    onAppearanceChange: () => {
      if (mapInstance) {
        applyTerrain(mapInstance, appearance.terrainEnabled, appearance.terrainExaggeration);
      }
      if (!route || !routeLayers) return;
      routeLayers.setAppearance(appearance, route, playback.progressM);
      if (mapInstance && playback.phase === 'follow') {
        updateCameraForPhase(
          mapInstance,
          {
            phase: playback.phase,
            phaseProgress: playback.phaseProgress,
            route,
            startView: appearance.startView,
            progressM: playback.progressM,
            followZoom: appearance.followZoom,
            followTilt: appearance.followTilt,
            rotationAngleLimitEnabled: appearance.rotationAngleLimitEnabled,
            rotationAngleMin: appearance.rotationAngleMin,
            rotationAngleMax: appearance.rotationAngleMax,
          },
          cameraSmoothContext(1 / 60),
        );
      }
    },
    onStartViewChange: () => {
      setStartView(
        { ...appearance.startView, zoom: Number(startZoomSlider.value) },
        true,
      );
    },
    onPhaseSpeedChange: () => {},
    onTransportChange: () => {},
  };

  const { syncFromState } = wireControls(ctx, {
    play: document.getElementById('btn-play') as HTMLButtonElement,
    pause: document.getElementById('btn-pause') as HTMLButtonElement,
    restart: document.getElementById('btn-restart') as HTMLButtonElement,
    loop: document.getElementById('loop-toggle') as HTMLInputElement,
    speedIntro: document.getElementById('speed-intro') as HTMLInputElement,
    speedIntroLabel: document.getElementById('speed-intro-label')!,
    speedFollow: document.getElementById('speed-follow') as HTMLInputElement,
    speedFollowLabel: document.getElementById('speed-follow-label')!,
    speedOutro: document.getElementById('speed-outro') as HTMLInputElement,
    speedOutroLabel: document.getElementById('speed-outro-label')!,
    riddenSwatch: document.getElementById('swatch-ridden') as HTMLButtonElement,
    ridden: document.getElementById('color-ridden') as HTMLInputElement,
    riddenOpacity: document.getElementById('opacity-ridden') as HTMLInputElement,
    riddenOpacityLabel: document.getElementById('opacity-ridden-label')!,
    unriddenSwatch: document.getElementById('swatch-unridden') as HTMLButtonElement,
    unridden: document.getElementById('color-unridden') as HTMLInputElement,
    unriddenOpacity: document.getElementById('opacity-unridden') as HTMLInputElement,
    unriddenOpacityLabel: document.getElementById('opacity-unridden-label')!,
    headUseRidden: document.getElementById('head-use-ridden') as HTMLInputElement,
    headColorBlock: document.getElementById('head-color-block')!,
    headSwatch: document.getElementById('swatch-head') as HTMLButtonElement,
    head: document.getElementById('color-head') as HTMLInputElement,
    headOpacity: document.getElementById('opacity-head') as HTMLInputElement,
    headOpacityLabel: document.getElementById('opacity-head-label')!,
    headToggle: document.getElementById('head-toggle') as HTMLInputElement,
    zoom: document.getElementById('zoom-slider') as HTMLInputElement,
    zoomLabel: document.getElementById('zoom-label')!,
    terrainToggle: document.getElementById('terrain-toggle') as HTMLInputElement,
    terrainExaggeration: document.getElementById('terrain-exaggeration') as HTMLInputElement,
    terrainExaggerationLabel: document.getElementById('terrain-exaggeration-label')!,
    terrainExaggerationRow: document.getElementById('terrain-exaggeration-row')!,
    followTilt: document.getElementById('follow-tilt') as HTMLInputElement,
    followTiltLabel: document.getElementById('follow-tilt-label')!,
    cameraDamping: document.getElementById('camera-damping') as HTMLInputElement,
    cameraDampingLabel: document.getElementById('camera-damping-label')!,
    rotationLimit: document.getElementById('rotation-limit') as HTMLInputElement,
    rotationLimitLabel: document.getElementById('rotation-limit-label')!,
    rotationAngleLimitToggle: document.getElementById(
      'rotation-angle-limit-toggle',
    ) as HTMLInputElement,
    rotationAngleRow: document.getElementById('rotation-angle-row')!,
    rotationAngleMin: document.getElementById('rotation-angle-min') as HTMLInputElement,
    rotationAngleMinLabel: document.getElementById('rotation-angle-min-label')!,
    rotationAngleMax: document.getElementById('rotation-angle-max') as HTMLInputElement,
    rotationAngleMaxLabel: document.getElementById('rotation-angle-max-label')!,
  });

  const applySettingsToUi = () => {
    syncFromState();
    syncMapStyleInput();
    startZoomSlider.value = String(appearance.startView.zoom);
    startZoomLabel.textContent = appearance.startView.zoom.toFixed(1);
    if (mapInstance && canEditStartView()) {
      applyStartView(mapInstance, appearance.startView);
    }
    if (route && routeLayers) {
      routeLayers.setAppearance(appearance, route, playback.progressM);
    }
    if (mapInstance) {
      applyTerrain(mapInstance, appearance.terrainEnabled, appearance.terrainExaggeration);
    }
  };

  const { syncInput: syncMapStyleInput } = wireMapStyle(
    () => mapStyleUrl,
    (url) => {
      mapStyleUrl = url;
    },
    (url, done) => applyMapStyle(url, done, true),
    {
      input: document.getElementById('map-style-url') as HTMLInputElement,
      apply: document.getElementById('btn-map-style-apply') as HTMLButtonElement,
      reset: document.getElementById('btn-map-style-reset') as HTMLButtonElement,
      status: document.getElementById('map-style-status')!,
    },
  );

  applySettingsToUi();

  wireStartViewZoom(startZoomSlider, startZoomLabel, appearance, ctx.onStartViewChange);

  wireProfilesPanel(
    {
      getStore: () => profileStore,
      appearance,
      playback,
      getMapStyleUrl: () => mapStyleUrl,
      onProfileApplied: () => {
        const profile = profileStore.profiles[profileStore.activeProfileId];
        if (profile) {
          const nextStyle = applyProfileSettings(appearance, playback, profile.settings);
          applyMapStyle(nextStyle, (err) => {
            if (!err) applySettingsToUi();
          }, true);
        } else {
          applySettingsToUi();
        }
      },
      onStoreChanged: () => {
        profileStore = loadProfileStore();
      },
    },
    {
      select: document.getElementById('profile-select') as HTMLSelectElement,
      save: document.getElementById('btn-profile-save') as HTMLButtonElement,
      saveDefaults: document.getElementById('btn-profile-save-defaults') as HTMLButtonElement,
      newProfile: document.getElementById('btn-profile-new') as HTMLButtonElement,
      rename: document.getElementById('btn-profile-rename') as HTMLButtonElement,
      deleteBtn: document.getElementById('btn-profile-delete') as HTMLButtonElement,
      exportBtn: document.getElementById('btn-profile-export') as HTMLButtonElement,
      importInput: document.getElementById('profile-import') as HTMLInputElement,
      status: document.getElementById('profile-status')!,
    },
  );

  wireKeyboard({
    togglePlayPause: () => togglePlayPause(ctx),
    restart: () => doRestart(ctx),
    toggleLoop: () => {
      const loop = document.getElementById('loop-toggle') as HTMLInputElement;
      loop.checked = !loop.checked;
      playback.loop = loop.checked;
    },
  });

  applyReducedMotionNote(document.getElementById('export-note')!);

  wireExportPanel(
    {
      getRoute: () => route,
      getGpx: () => gpxFile,
      appearance,
      playback,
      getMapStyleUrl: () => mapStyleUrl,
      renderFrame: renderExportFrame,
      onExportBegin: prepareForExport,
      setExportRenderFps: (fps) => {
        exportRenderFps = fps;
      },
      onCaptureRetry: async () => {
        if (mapInstance) await waitForMapIdle(mapInstance);
      },
    },
    {
      panel: document.getElementById('export-panel')!,
      note: document.getElementById('export-note')!,
      consentLabel: document.getElementById('server-consent-label') as HTMLLabelElement,
      consent: document.getElementById('server-consent') as HTMLInputElement,
      btnClient: document.getElementById('btn-export-client') as HTMLButtonElement,
      btnServer: document.getElementById('btn-export-server') as HTMLButtonElement,
      progress: document.getElementById('export-progress') as HTMLProgressElement,
      download: document.getElementById('export-download') as HTMLAnchorElement,
    },
  );

  if (import.meta.env.DEV) {
    installDevExportTest({
      getRoute: () => route,
      getGpx: () => gpxFile,
      appearance,
      playback,
      getMapStyleUrl: () => mapStyleUrl,
      renderFrame: renderExportFrame,
      onExportBegin: prepareForExport,
      setExportRenderFps: (fps) => {
        exportRenderFps = fps;
      },
      onCaptureRetry: async () => {
        if (mapInstance) await waitForMapIdle(mapInstance);
      },
    });
  }

  fileInput.addEventListener('change', () => {
    const f = fileInput.files?.[0];
    if (f) void loadGpx(f);
  });

  trackSelect.addEventListener('change', () => {
    void selectTrack(trackSelect.value);
  });

  dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('drag-over');
  });
  dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
  dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('drag-over');
    const f = e.dataTransfer?.files[0];
    if (f?.name.toLowerCase().endsWith('.gpx')) void loadGpx(f);
  });

  requestAnimationFrame(tick);
}

bootstrap();
