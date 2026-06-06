import type { LineString } from 'geojson';

export interface RouteSegment {
  startM: number;
  endM: number;
  durationS: number;
}

export interface Route {
  coordinates: [number, number][];
  cumulativeMeters: number[];
  totalMeters: number;
  segments: RouteSegment[];
  geojson: LineString;
}

export interface GpxTrack {
  id: string;
  name: string;
  pointCount: number;
  /** WGS84 [lng, lat] from parse — used to build Route without re-parsing GPX */
  coordinates: [number, number][];
  route: Route | null;
}

export interface GpxFile {
  name: string;
  raw: ArrayBuffer;
  tracks: GpxTrack[];
}

/** Opening-shot map framing (pan/zoom), not a position along the GPX track. */
export interface StartView {
  center: [number, number];
  zoom: number;
}

export interface AppearanceSettings {
  riddenColor: string;
  unriddenColor: string;
  headEnabled: boolean;
  headUseRiddenColor: boolean;
  headColor: string;
  /** Follow-phase Mapbox zoom level (typically 5–18) */
  followZoom: number;
  terrainEnabled: boolean;
  terrainExaggeration: number;
  /** 0 = off, 100 = heavy damping on tilt and bearing only */
  cameraDamping: number;
  /** Follow-phase camera pitch in degrees (0–85) */
  followTilt: number;
  /** Max bearing change while following (degrees per second) */
  rotationLimit: number;
  /** When true, bearing is clamped to rotationAngleMin–rotationAngleMax */
  rotationAngleLimitEnabled: boolean;
  rotationAngleMin: number;
  rotationAngleMax: number;
  startView: StartView;
}

export type AnimationPhase =
  | 'idle'
  | 'intro_open'
  | 'intro_zoom_to_geo_start'
  | 'follow'
  | 'outro_zoom'
  | 'hold'
  | 'complete';

export interface PhaseSpeed {
  intro: number;
  follow: number;
  outro: number;
}

export interface PlaybackState {
  phase: AnimationPhase;
  playing: boolean;
  paused: boolean;
  loop: boolean;
  phaseSpeed: PhaseSpeed;
  progressM: number;
  phaseStartedAt: number;
  phaseProgress: number;
}

/** Serializable animation settings (no route/GPX). */
export interface ProfileSettings {
  version: 1;
  /** mapbox://styles/{owner}/{id} */
  mapStyleUrl: string;
  appearance: AppearanceSettings;
  phaseSpeed: PhaseSpeed;
  loop: boolean;
}

export interface StoredProfile {
  id: string;
  name: string;
  updatedAt: string;
  settings: ProfileSettings;
}

export interface ProfileStore {
  version: 1;
  activeProfileId: string;
  profiles: Record<string, StoredProfile>;
}

export interface AnimationManifest {
  version: 1;
  appearance: AppearanceSettings;
  playback: { phaseSpeed: PhaseSpeed; startView: StartView };
  route: LineString & { totalMeters: number; segments: RouteSegment[] };
  camera: { introS: number; mainS: number; outroS: number; holdS: number };
  map: { styleUrl: string };
  resolution: { width: number; height: number };
  fps: number;
}
