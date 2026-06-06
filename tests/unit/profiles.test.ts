import { describe, expect, it } from 'vitest';
import { applyProfileSettings, createDefaultProfileSettings, snapshotProfileSettings } from '../../src/profiles/settings';
import {
  createDefaultStore,
  createProfile,
  DEFAULTS_PROFILE_ID,
  deleteProfile,
  updateProfileSettings,
} from '../../src/profiles/store';
import { createPlaybackState } from '../../src/animation/sequencer';
import { DEFAULT_APPEARANCE } from '../../src/config';
import type { AppearanceSettings } from '../../src/types';

// Re-export parse for test - importStoreJson uses parseStore internally
// Test via exportStoreJson roundtrip pattern in store

describe('profile settings', () => {
  it('round-trips appearance and timing via snapshot/apply', () => {
    const appearance: AppearanceSettings = {
      ...DEFAULT_APPEARANCE,
      startView: { ...DEFAULT_APPEARANCE.startView },
      followZoom: 12,
      cameraDamping: 42,
    };
    const playback = createPlaybackState();
    playback.phaseSpeed.follow = 2;
    playback.loop = true;

    const snap = snapshotProfileSettings(appearance, playback, 'mapbox://styles/mapbox/outdoors-v12');
    appearance.followZoom = 5;
    playback.phaseSpeed.follow = 1;

    applyProfileSettings(appearance, playback, snap);
    expect(appearance.followZoom).toBe(12);
    expect(appearance.cameraDamping).toBe(42);
    expect(playback.phaseSpeed.follow).toBe(2);
    expect(playback.loop).toBe(true);
    expect(snap.mapStyleUrl).toBe('mapbox://styles/mapbox/outdoors-v12');
  });
});

describe('profile store', () => {
  it('creates defaults profile', () => {
    const store = createDefaultStore();
    expect(store.profiles[DEFAULTS_PROFILE_ID]).toBeDefined();
    expect(store.activeProfileId).toBe(DEFAULTS_PROFILE_ID);
  });

  it('creates and deletes user profiles', () => {
    const store = createDefaultStore();
    const settings = createDefaultProfileSettings();
    settings.appearance.followZoom = 9;
    createProfile(store, 'Trail', settings);
    const ids = Object.keys(store.profiles);
    expect(ids.length).toBe(2);
    const customId = ids.find((id) => id !== DEFAULTS_PROFILE_ID)!;
    expect(deleteProfile(store, customId)).toBe(true);
    expect(Object.keys(store.profiles).length).toBe(1);
    expect(deleteProfile(store, DEFAULTS_PROFILE_ID)).toBe(false);
  });

  it('updates profile settings JSON', () => {
    const store = createDefaultStore();
    const settings = createDefaultProfileSettings();
    settings.appearance.followTilt = 30;
    updateProfileSettings(store, DEFAULTS_PROFILE_ID, settings);
    expect(store.profiles[DEFAULTS_PROFILE_ID].settings.appearance.followTilt).toBe(30);
  });
});
