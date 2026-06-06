import { EXPORT_FPS, EXPORT_RESOLUTION, phaseDurations } from '../config';
import type { AnimationManifest, AppearanceSettings, PhaseSpeed, Route } from '../types';

export function buildAnimationManifest(
  appearance: AppearanceSettings,
  route: Route,
  phaseSpeed: PhaseSpeed,
  mapStyleUrl: string,
): AnimationManifest {
  const camera = phaseDurations(phaseSpeed);
  return {
    version: 1,
    appearance: {
      ...appearance,
      startView: { ...appearance.startView },
    },
    playback: {
      phaseSpeed: { ...phaseSpeed },
      startView: { ...appearance.startView },
    },
    route: {
      ...route.geojson,
      totalMeters: route.totalMeters,
      segments: route.segments,
    },
    camera: {
      introS: camera.introOpenS + camera.introZoomS,
      mainS: camera.mainFollowS,
      outroS: camera.outroZoomS,
      holdS: camera.holdS,
    },
    map: { styleUrl: mapStyleUrl },
    resolution: { ...EXPORT_RESOLUTION },
    fps: EXPORT_FPS,
  };
}
