import { createDefaultProfileSettings, migrateProfileSettings } from './settings';
import type { ProfileSettings, ProfileStore, StoredProfile } from '../types';

export const PROFILE_STORE_KEY = 'route-animation-profiles';
export const DEFAULTS_PROFILE_ID = 'defaults';

function newProfileId(): string {
  return `profile_${Date.now()}_${Math.random().toString(36).slice(2, 9)}`;
}

export function createDefaultStore(): ProfileStore {
  const now = new Date().toISOString();
  const settings = createDefaultProfileSettings();
  return {
    version: 1,
    activeProfileId: DEFAULTS_PROFILE_ID,
    profiles: {
      [DEFAULTS_PROFILE_ID]: {
        id: DEFAULTS_PROFILE_ID,
        name: 'Defaults',
        updatedAt: now,
        settings,
      },
    },
  };
}

function isValidSettings(raw: unknown): raw is ProfileSettings {
  if (!raw || typeof raw !== 'object') return false;
  const s = raw as ProfileSettings;
  return s.version === 1 && !!s.appearance && !!s.phaseSpeed;
}

function parseStore(raw: string): ProfileStore | null {
  try {
    const data = JSON.parse(raw) as ProfileStore;
    if (data.version !== 1 || !data.profiles || typeof data.profiles !== 'object') {
      return null;
    }
    for (const profile of Object.values(data.profiles)) {
      if (!profile.id || !profile.name || !isValidSettings(profile.settings)) return null;
      profile.settings = migrateProfileSettings(profile.settings);
    }
    if (!data.profiles[data.activeProfileId]) return null;
    return data;
  } catch {
    return null;
  }
}

export function loadProfileStore(): ProfileStore {
  if (typeof localStorage === 'undefined') return createDefaultStore();
  const raw = localStorage.getItem(PROFILE_STORE_KEY);
  if (!raw) return createDefaultStore();
  const parsed = parseStore(raw);
  if (!parsed) return createDefaultStore();
  if (!parsed.profiles[DEFAULTS_PROFILE_ID]) {
    parsed.profiles[DEFAULTS_PROFILE_ID] = createDefaultStore().profiles[DEFAULTS_PROFILE_ID];
  }
  for (const profile of Object.values(parsed.profiles)) {
    profile.settings = migrateProfileSettings(profile.settings);
  }
  return parsed;
}

export function saveProfileStore(store: ProfileStore): void {
  if (typeof localStorage === 'undefined') return;
  localStorage.setItem(PROFILE_STORE_KEY, JSON.stringify(store));
}

export function listProfiles(store: ProfileStore): StoredProfile[] {
  return Object.values(store.profiles).sort((a, b) => {
    if (a.id === DEFAULTS_PROFILE_ID) return -1;
    if (b.id === DEFAULTS_PROFILE_ID) return 1;
    return a.name.localeCompare(b.name);
  });
}

export function createProfile(store: ProfileStore, name: string, settings: ProfileSettings): StoredProfile {
  const id = newProfileId();
  const profile: StoredProfile = {
    id,
    name: name.trim() || 'Untitled',
    updatedAt: new Date().toISOString(),
    settings: JSON.parse(JSON.stringify(settings)) as ProfileSettings,
  };
  store.profiles[id] = profile;
  store.activeProfileId = id;
  saveProfileStore(store);
  return profile;
}

export function updateProfileSettings(
  store: ProfileStore,
  profileId: string,
  settings: ProfileSettings,
): void {
  const profile = store.profiles[profileId];
  if (!profile) return;
  profile.settings = JSON.parse(JSON.stringify(settings)) as ProfileSettings;
  profile.updatedAt = new Date().toISOString();
  saveProfileStore(store);
}

export function renameProfile(store: ProfileStore, profileId: string, name: string): void {
  const profile = store.profiles[profileId];
  if (!profile) return;
  profile.name = name.trim() || profile.name;
  profile.updatedAt = new Date().toISOString();
  saveProfileStore(store);
}

export function deleteProfile(store: ProfileStore, profileId: string): boolean {
  if (profileId === DEFAULTS_PROFILE_ID) return false;
  if (!store.profiles[profileId]) return false;
  delete store.profiles[profileId];
  if (store.activeProfileId === profileId) {
    store.activeProfileId = DEFAULTS_PROFILE_ID;
  }
  saveProfileStore(store);
  return true;
}

export function setActiveProfile(store: ProfileStore, profileId: string): StoredProfile | null {
  const profile = store.profiles[profileId];
  if (!profile) return null;
  store.activeProfileId = profileId;
  saveProfileStore(store);
  return profile;
}

export function exportStoreJson(store: ProfileStore): string {
  return JSON.stringify(store, null, 2);
}

export function importStoreJson(raw: string): ProfileStore | null {
  const parsed = parseStore(raw);
  if (!parsed) return null;
  if (!parsed.profiles[DEFAULTS_PROFILE_ID]) {
    parsed.profiles[DEFAULTS_PROFILE_ID] = createDefaultStore().profiles[DEFAULTS_PROFILE_ID];
  }
  saveProfileStore(parsed);
  return parsed;
}
