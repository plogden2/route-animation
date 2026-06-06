import {
  createProfile,
  DEFAULTS_PROFILE_ID,
  deleteProfile,
  exportStoreJson,
  importStoreJson,
  listProfiles,
  renameProfile,
  setActiveProfile,
  updateProfileSettings,
} from '../profiles/store';
import { snapshotProfileSettings } from '../profiles/settings';
import type { AppearanceSettings, PlaybackState, ProfileStore } from '../types';

export interface ProfilesPanelContext {
  getStore: () => ProfileStore;
  appearance: AppearanceSettings;
  playback: PlaybackState;
  getMapStyleUrl: () => string;
  onProfileApplied: () => void;
  onStoreChanged: () => void;
}

export function wireProfilesPanel(
  ctx: ProfilesPanelContext,
  els: {
    select: HTMLSelectElement;
    save: HTMLButtonElement;
    saveDefaults: HTMLButtonElement;
    newProfile: HTMLButtonElement;
    rename: HTMLButtonElement;
    deleteBtn: HTMLButtonElement;
    exportBtn: HTMLButtonElement;
    importInput: HTMLInputElement;
    status: HTMLElement;
  },
): void {
  const setStatus = (msg: string) => {
    els.status.textContent = msg;
  };

  const refreshSelect = () => {
    const store = ctx.getStore();
    const current = store.activeProfileId;
    els.select.replaceChildren();
    for (const profile of listProfiles(store)) {
      const opt = document.createElement('option');
      opt.value = profile.id;
      opt.textContent = profile.name;
      els.select.appendChild(opt);
    }
    els.select.value = current;
    els.deleteBtn.disabled = current === DEFAULTS_PROFILE_ID;
  };

  const applyProfile = (profileId: string) => {
    const store = ctx.getStore();
    const profile = setActiveProfile(store, profileId);
    if (!profile) return;
    ctx.onProfileApplied();
    refreshSelect();
    setStatus(`Loaded “${profile.name}”`);
  };

  els.select.addEventListener('change', () => {
    applyProfile(els.select.value);
  });

  els.save.addEventListener('click', () => {
    const store = ctx.getStore();
    const id = store.activeProfileId;
    const settings = snapshotProfileSettings(
      ctx.appearance,
      ctx.playback,
      ctx.getMapStyleUrl(),
    );
    updateProfileSettings(store, id, settings);
    ctx.onStoreChanged();
    refreshSelect();
    const name = store.profiles[id]?.name ?? 'Profile';
    setStatus(`Saved “${name}”`);
  });

  els.saveDefaults.addEventListener('click', () => {
    const store = ctx.getStore();
    const settings = snapshotProfileSettings(
      ctx.appearance,
      ctx.playback,
      ctx.getMapStyleUrl(),
    );
    updateProfileSettings(store, DEFAULTS_PROFILE_ID, settings);
    ctx.onStoreChanged();
    refreshSelect();
    setStatus('Saved current settings as Defaults');
  });

  els.newProfile.addEventListener('click', () => {
    const name = window.prompt('Profile name');
    if (name === null) return;
    const store = ctx.getStore();
    const settings = snapshotProfileSettings(
      ctx.appearance,
      ctx.playback,
      ctx.getMapStyleUrl(),
    );
    const profile = createProfile(store, name, settings);
    ctx.onProfileApplied();
    ctx.onStoreChanged();
    refreshSelect();
    setStatus(`Created “${profile.name}”`);
  });

  els.rename.addEventListener('click', () => {
    const store = ctx.getStore();
    const id = store.activeProfileId;
    const current = store.profiles[id];
    if (!current || id === DEFAULTS_PROFILE_ID) {
      setStatus('Defaults cannot be renamed');
      return;
    }
    const name = window.prompt('Rename profile', current.name);
    if (name === null || !name.trim()) return;
    renameProfile(store, id, name);
    ctx.onStoreChanged();
    refreshSelect();
    setStatus(`Renamed to “${name.trim()}”`);
  });

  els.deleteBtn.addEventListener('click', () => {
    const store = ctx.getStore();
    const id = store.activeProfileId;
    if (id === DEFAULTS_PROFILE_ID) return;
    const name = store.profiles[id]?.name ?? 'profile';
    if (!window.confirm(`Delete profile “${name}”?`)) return;
    deleteProfile(store, id);
    ctx.onProfileApplied();
    ctx.onStoreChanged();
    refreshSelect();
    setStatus(`Deleted “${name}”`);
  });

  els.exportBtn.addEventListener('click', () => {
    const json = exportStoreJson(ctx.getStore());
    const blob = new Blob([json], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'route-animation-profiles.json';
    a.click();
    URL.revokeObjectURL(url);
    setStatus('Exported profiles JSON');
  });

  els.importInput.addEventListener('change', () => {
    const file = els.importInput.files?.[0];
    els.importInput.value = '';
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : '';
      const imported = importStoreJson(text);
      if (!imported) {
        setStatus('Invalid profiles JSON');
        return;
      }
      ctx.onProfileApplied();
      ctx.onStoreChanged();
      refreshSelect();
      setStatus('Imported profiles');
    };
    reader.readAsText(file);
  });

  refreshSelect();
}
