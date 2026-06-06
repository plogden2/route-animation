import mapboxgl from 'mapbox-gl';
import { followCameraOffsetMeters, followMapZoom } from '../config';
import { boundsFromCoordinates } from '../map/bounds';
import { clampBearingToArc } from './bearing-limit';
import type { CameraSmoother, CameraSmoothParams, CameraView } from './camera-smooth';
import { lerpBearing } from './camera-smooth';
import { coordinateAtDistance } from './progress';
import type { AnimationPhase, PhaseSpeed, Route, StartView } from '../types';

export function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

const BEARING_LOOK_M = 30;

export function bearingAlongRoute(route: Route, distanceM: number): number {
  const behind = coordinateAtDistance(route, Math.max(0, distanceM - BEARING_LOOK_M));
  const ahead = coordinateAtDistance(route, distanceM + BEARING_LOOK_M);
  const dLon = ahead[0] - behind[0];
  const dLat = ahead[1] - behind[1];
  return ((Math.atan2(dLon, dLat) * 180) / Math.PI + 360) % 360;
}

/** Map center for follow camera; offset behind the head when pitched. */
export function followCenterAtProgress(
  route: Route,
  progressM: number,
  pitch: number,
  zoom: number,
): [number, number] {
  const offsetM = followCameraOffsetMeters(pitch, zoom);
  return coordinateAtDistance(route, Math.max(0, progressM - offsetM));
}

export interface CameraFrameInput {
  phase: AnimationPhase;
  phaseProgress: number;
  route: Route;
  startView: StartView;
  progressM: number;
  followZoom: number;
  followTilt: number;
  rotationAngleLimitEnabled: boolean;
  rotationAngleMin: number;
  rotationAngleMax: number;
}

export interface CameraSmoothContext {
  smoother: CameraSmoother;
  dt: number;
  damping: number;
  rotationLimitDegPerSec: number;
  phaseSpeed: PhaseSpeed;
}

function applyView(map: mapboxgl.Map, view: CameraView): void {
  map.jumpTo({
    center: view.center,
    zoom: view.zoom,
    bearing: view.bearing,
    pitch: view.pitch,
  });
}

function fitRouteCamera(map: mapboxgl.Map, route: Route): CameraView | null {
  const bounds = boundsFromCoordinates(route.coordinates);
  const fit = map.cameraForBounds(bounds, { padding: 60, maxZoom: 15 });
  if (!fit?.center || fit.zoom === undefined) return null;
  const center = mapboxgl.LngLat.convert(fit.center);
  return {
    center: [center.lng, center.lat],
    zoom: fit.zoom,
    bearing: fit.bearing ?? 0,
    pitch: fit.pitch ?? 0,
  };
}

function followTarget(
  route: Route,
  progressM: number,
  followZoom: number,
  followTilt: number,
  rotationAngleLimitEnabled: boolean,
  rotationAngleMin: number,
  rotationAngleMax: number,
): CameraView {
  let bearing = bearingAlongRoute(route, progressM);
  if (rotationAngleLimitEnabled) {
    bearing = clampBearingToArc(bearing, rotationAngleMin, rotationAngleMax);
  }
  const zoom = followMapZoom(followZoom);
  return {
    center: followCenterAtProgress(route, progressM, followTilt, zoom),
    zoom,
    bearing,
    pitch: followTilt,
  };
}

export function updateCameraForPhase(
  map: mapboxgl.Map,
  input: CameraFrameInput,
  smooth?: CameraSmoothContext,
): void {
  const {
    phase,
    phaseProgress,
    route,
    startView,
    progressM,
    followZoom,
    followTilt,
    rotationAngleLimitEnabled,
    rotationAngleMin,
    rotationAngleMax,
  } = input;
  const followZoomLevel = followMapZoom(followZoom);

  switch (phase) {
    case 'intro_open': {
      const view: CameraView = {
        center: startView.center,
        zoom: startView.zoom,
        bearing: 0,
        pitch: 0,
      };
      smooth?.smoother.reset(view);
      applyView(map, view);
      break;
    }
    case 'intro_zoom_to_geo_start': {
      const pitch = lerp(0, followTilt, phaseProgress);
      const zoom = lerp(startView.zoom, followZoomLevel, phaseProgress);
      const followStart = followCenterAtProgress(route, 0, pitch, zoom);
      const view: CameraView = {
        center: [
          lerp(startView.center[0], followStart[0], phaseProgress),
          lerp(startView.center[1], followStart[1], phaseProgress),
        ],
        zoom,
        bearing: 0,
        pitch,
      };
      smooth?.smoother.reset(view);
      applyView(map, view);
      break;
    }
    case 'follow': {
      const target = followTarget(
        route,
        progressM,
        followZoom,
        followTilt,
        rotationAngleLimitEnabled,
        rotationAngleMin,
        rotationAngleMax,
      );
      if (smooth && smooth.dt > 0) {
        const params: CameraSmoothParams = {
          damping: smooth.damping,
          followSpeed: smooth.phaseSpeed.follow,
          rotationLimitDegPerSec: smooth.rotationLimitDegPerSec,
          dt: smooth.dt,
        };
        applyView(map, smooth.smoother.step(target, params));
      } else {
        smooth?.smoother.reset(target);
        applyView(map, target);
      }
      break;
    }
    case 'outro_zoom':
    case 'hold': {
      const fromView = followTarget(
        route,
        route.totalMeters,
        followZoom,
        followTilt,
        rotationAngleLimitEnabled,
        rotationAngleMin,
        rotationAngleMax,
      );
      const endView = fitRouteCamera(map, route);
      if (!endView) break;
      const t = phase === 'hold' ? 1 : Math.max(0, Math.min(1, phaseProgress));
      const view: CameraView = {
        center: [
          lerp(fromView.center[0], endView.center[0], t),
          lerp(fromView.center[1], endView.center[1], t),
        ],
        zoom: lerp(fromView.zoom, endView.zoom, t),
        bearing: lerpBearing(fromView.bearing, endView.bearing, t),
        pitch: lerp(fromView.pitch, endView.pitch, t),
      };
      smooth?.smoother.reset(view);
      applyView(map, view);
      break;
    }
    default:
      break;
  }
}
