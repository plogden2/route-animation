import type { PhaseSpeed } from './types';

export const DEFAULT_DURATIONS = {
  introOpenS: 2,
  introZoomS: 2,
  mainFollowS: 10,
  outroZoomS: 2,
  holdS: 2.5,
} as const;

export const EXPORT_FPS = 30;
export const EXPORT_RESOLUTION = { width: 3840, height: 2160 } as const;
export const MAX_VERTICES = 25_000;
export const SIMPLIFY_TOLERANCE = 0.00001;

/** Follow-phase Mapbox zoom level (stored directly on appearance.followZoom). */
export const FOLLOW_ZOOM = {
  min: 5,
  max: 18,
  step: 0.1,
  default: 11,
} as const;

export const CAMERA_TILT = { min: 0, max: 85, default: 55, step: 1 } as const;

/** Camera center back-offset at reference pitch/zoom (meters along route behind the head). */
export const FOLLOW_CAMERA_OFFSET = {
  refPitch: 60,
  refZoom: 11,
  refMeters: 150,
} as const;

/** Meters to place map center behind the head; zero when looking straight down. */
export function followCameraOffsetMeters(pitch: number, zoom: number): number {
  if (pitch <= 0) return 0;
  const pitchRad = (pitch * Math.PI) / 180;
  const refRad = (FOLLOW_CAMERA_OFFSET.refPitch * Math.PI) / 180;
  const pitchScale = Math.sin(pitchRad) / Math.sin(refRad);
  const zoomScale = 2 ** (FOLLOW_CAMERA_OFFSET.refZoom - zoom);
  return FOLLOW_CAMERA_OFFSET.refMeters * pitchScale * zoomScale;
}

/** Max bearing change while following (degrees per second). */
export const ROTATION_LIMIT = { min: 5, max: 360, default: 120, step: 5 } as const;

/** Allowed camera bearing arc while following (degrees, 0–360). */
export const ROTATION_ANGLE = {
  min: 0,
  max: 360,
  step: 5,
  defaultMin: 90,
  defaultMax: 270,
} as const;

/** Convert legacy 0–100 slider values; otherwise clamp to z5–z18. */
export function normalizeFollowZoom(value: number): number {
  const isLegacy =
    Number.isInteger(value) &&
    value >= 0 &&
    value <= 100 &&
    (value < FOLLOW_ZOOM.min || value > FOLLOW_ZOOM.max);
  const z = isLegacy
    ? FOLLOW_ZOOM.min + (value / 100) * (FOLLOW_ZOOM.max - FOLLOW_ZOOM.min)
    : value;
  return Math.max(FOLLOW_ZOOM.min, Math.min(FOLLOW_ZOOM.max, z));
}

export function followMapZoom(followZoom: number): number {
  return normalizeFollowZoom(followZoom);
}

export function formatFollowZoomLabel(followZoom: number): string {
  return `z${followMapZoom(followZoom).toFixed(1)}`;
}

export const PHASE_SPEED = { min: 0.25, max: 4, default: 1 } as const;

export const DEFAULT_PHASE_SPEED: PhaseSpeed = {
  intro: PHASE_SPEED.default,
  follow: PHASE_SPEED.default,
  outro: PHASE_SPEED.default,
};

function clampPhaseSpeed(v: number): number {
  return Math.max(PHASE_SPEED.min, Math.min(PHASE_SPEED.max, v));
}

export function phaseDurations(phaseSpeed: PhaseSpeed) {
  const intro = clampPhaseSpeed(phaseSpeed.intro);
  const follow = clampPhaseSpeed(phaseSpeed.follow);
  const outro = clampPhaseSpeed(phaseSpeed.outro);
  return {
    introOpenS: DEFAULT_DURATIONS.introOpenS / intro,
    introZoomS: DEFAULT_DURATIONS.introZoomS / intro,
    mainFollowS: DEFAULT_DURATIONS.mainFollowS / follow,
    outroZoomS: DEFAULT_DURATIONS.outroZoomS / outro,
    holdS: DEFAULT_DURATIONS.holdS,
  };
}

export const CAMERA_DAMPING = { min: 0, max: 100, default: 70 } as const;

export const TERRAIN = {
  exaggerationMin: 0.5,
  exaggerationMax: 20,
  exaggerationStep: 0.1,
  defaultExaggeration: 1.5,
} as const;

export const START_VIEW_ZOOM = { min: 3, max: 18, default: 12 } as const;

export const DEFAULT_START_VIEW = {
  center: [-122.4194, 37.7749] as [number, number],
  zoom: START_VIEW_ZOOM.default,
};

export const DEFAULT_APPEARANCE = {
  riddenColor: '#00d4aa',
  unriddenColor: '#667085',
  headEnabled: true,
  headUseRiddenColor: true,
  headColor: '#00d4aa',
  followZoom: FOLLOW_ZOOM.default,
  terrainEnabled: false,
  terrainExaggeration: TERRAIN.defaultExaggeration,
  cameraDamping: CAMERA_DAMPING.default,
  followTilt: CAMERA_TILT.default,
  rotationLimit: ROTATION_LIMIT.default,
  rotationAngleLimitEnabled: false,
  rotationAngleMin: ROTATION_ANGLE.defaultMin,
  rotationAngleMax: ROTATION_ANGLE.defaultMax,
  startView: DEFAULT_START_VIEW,
} as const;

export function getMapboxToken(): string | undefined {
  const token = import.meta.env.VITE_MAPBOX_TOKEN;
  return token && token !== 'pk.your_token_here' ? token : undefined;
}

export function getExportApiUrl(): string | undefined {
  return import.meta.env.VITE_EXPORT_API_URL || undefined;
}

export function scaledDurations(speedMultiplier: number) {
  return phaseDurations({
    intro: speedMultiplier,
    follow: speedMultiplier,
    outro: speedMultiplier,
  });
}
