import { DEFAULT_APPEARANCE, DEFAULT_PHASE_SPEED } from '../config';
import { DEFAULT_MAP_STYLE } from '../map/map-style';
import type { AppearanceSettings, PhaseSpeed, PlaybackState, ProfileSettings } from '../types';

export function migrateProfileSettings(settings: ProfileSettings): ProfileSettings {
  if (!settings.mapStyleUrl) {
    settings.mapStyleUrl = DEFAULT_MAP_STYLE;
  }
  return settings;
}

export function createDefaultProfileSettings(): ProfileSettings {
  return {
    version: 1,
    mapStyleUrl: DEFAULT_MAP_STYLE,
    appearance: {
      ...DEFAULT_APPEARANCE,
      startView: { ...DEFAULT_APPEARANCE.startView },
    },
    phaseSpeed: { ...DEFAULT_PHASE_SPEED },
    loop: false,
  };
}

export function snapshotProfileSettings(
  appearance: AppearanceSettings,
  playback: PlaybackState,
  mapStyleUrl: string,
): ProfileSettings {
  return {
    version: 1,
    mapStyleUrl,
    appearance: JSON.parse(JSON.stringify(appearance)) as AppearanceSettings,
    phaseSpeed: { ...playback.phaseSpeed },
    loop: playback.loop,
  };
}

export function applyProfileSettings(
  appearance: AppearanceSettings,
  playback: PlaybackState,
  settings: ProfileSettings,
): string {
  const migrated = migrateProfileSettings(settings);
  const next = migrated.appearance;
  Object.assign(appearance, {
    ...next,
    startView: { ...next.startView },
  });
  playback.phaseSpeed = { ...migrated.phaseSpeed };
  playback.loop = migrated.loop;
  return migrated.mapStyleUrl;
}
