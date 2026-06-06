import {
  FOLLOW_ZOOM,
  followMapZoom,
  formatFollowZoomLabel,
  PHASE_SPEED,
  START_VIEW_ZOOM,
  TERRAIN,
  CAMERA_DAMPING,
  CAMERA_TILT,
  ROTATION_LIMIT,
  ROTATION_ANGLE,
} from '../config';
import type { AppearanceSettings, PlaybackState } from '../types';
import { applyColorToPickers, wireColorPicker } from './color';
import type { PlaybackClock } from '../animation/clock';
import {
  pauseClock,
  resumeClock,
  resetClock,
  startClock,
} from '../animation/clock';
import {
  pausePlayback,
  resumePlayback,
  restartPlayback,
  startPlayback,
  stopToIdle,
} from '../animation/sequencer';

export interface ControlsContext {
  playback: PlaybackState;
  clock: PlaybackClock;
  appearance: AppearanceSettings;
  onAppearanceChange: () => void;
  onStartViewChange: () => void;
  onPhaseSpeedChange: () => void;
  onTransportChange: () => void;
}

function wirePhaseSpeedSlider(
  slider: HTMLInputElement,
  label: HTMLElement,
  get: () => number,
  set: (v: number) => void,
  onChange: () => void,
): void {
  slider.min = String(PHASE_SPEED.min);
  slider.max = String(PHASE_SPEED.max);
  slider.step = '0.25';
  slider.value = String(get());
  label.textContent = `${get()}×`;
  slider.addEventListener('input', () => {
    set(Number(slider.value));
    label.textContent = `${get()}×`;
    onChange();
  });
}

export type ControlsElements = {
  play: HTMLButtonElement;
  pause: HTMLButtonElement;
  restart: HTMLButtonElement;
  loop: HTMLInputElement;
  speedIntro: HTMLInputElement;
  speedIntroLabel: HTMLElement;
  speedFollow: HTMLInputElement;
  speedFollowLabel: HTMLElement;
  speedOutro: HTMLInputElement;
  speedOutroLabel: HTMLElement;
  riddenSwatch: HTMLButtonElement;
  ridden: HTMLInputElement;
  riddenOpacity: HTMLInputElement;
  riddenOpacityLabel: HTMLElement;
  unriddenSwatch: HTMLButtonElement;
  unridden: HTMLInputElement;
  unriddenOpacity: HTMLInputElement;
  unriddenOpacityLabel: HTMLElement;
  headSwatch: HTMLButtonElement;
  head: HTMLInputElement;
  headOpacity: HTMLInputElement;
  headOpacityLabel: HTMLElement;
  headUseRidden: HTMLInputElement;
  headColorBlock: HTMLElement;
  headToggle: HTMLInputElement;
  zoom: HTMLInputElement;
  zoomLabel: HTMLElement;
  terrainToggle: HTMLInputElement;
  terrainExaggeration: HTMLInputElement;
  terrainExaggerationLabel: HTMLElement;
  terrainExaggerationRow: HTMLElement;
  followTilt: HTMLInputElement;
  followTiltLabel: HTMLElement;
  cameraDamping: HTMLInputElement;
  cameraDampingLabel: HTMLElement;
  rotationLimit: HTMLInputElement;
  rotationLimitLabel: HTMLElement;
  rotationAngleLimitToggle: HTMLInputElement;
  rotationAngleRow: HTMLElement;
  rotationAngleMin: HTMLInputElement;
  rotationAngleMinLabel: HTMLElement;
  rotationAngleMax: HTMLInputElement;
  rotationAngleMaxLabel: HTMLElement;
};

export function wireControls(
  ctx: ControlsContext,
  els: ControlsElements,
): { syncFromState: () => void } {
  const { playback, clock, appearance } = ctx;

  els.play.addEventListener('click', () => {
    if (playback.phase === 'idle' || playback.phase === 'complete') {
      startPlayback(playback);
      startClock(clock);
      ctx.onTransportChange();
    } else if (playback.paused) {
      resumePlayback(playback);
      resumeClock(clock);
      ctx.onTransportChange();
    }
  });

  els.pause.addEventListener('click', () => {
    pausePlayback(playback);
    pauseClock(clock);
    ctx.onTransportChange();
  });

  els.restart.addEventListener('click', () => {
    restartPlayback(playback);
    resetClock(clock);
    startClock(clock);
    ctx.onTransportChange();
  });

  els.loop.addEventListener('change', () => {
    playback.loop = els.loop.checked;
  });

  wirePhaseSpeedSlider(
    els.speedIntro,
    els.speedIntroLabel,
    () => playback.phaseSpeed.intro,
    (v) => {
      playback.phaseSpeed.intro = v;
    },
    ctx.onPhaseSpeedChange,
  );
  wirePhaseSpeedSlider(
    els.speedFollow,
    els.speedFollowLabel,
    () => playback.phaseSpeed.follow,
    (v) => {
      playback.phaseSpeed.follow = v;
    },
    ctx.onPhaseSpeedChange,
  );
  wirePhaseSpeedSlider(
    els.speedOutro,
    els.speedOutroLabel,
    () => playback.phaseSpeed.outro,
    (v) => {
      playback.phaseSpeed.outro = v;
    },
    ctx.onPhaseSpeedChange,
  );

  wireColorPicker(
    {
      swatch: els.riddenSwatch,
      colorInput: els.ridden,
      opacitySlider: els.riddenOpacity,
      opacityLabel: els.riddenOpacityLabel,
    },
    () => appearance.riddenColor,
    (rgba) => {
      appearance.riddenColor = rgba;
    },
    () => ctx.onAppearanceChange(),
  );

  wireColorPicker(
    {
      swatch: els.unriddenSwatch,
      colorInput: els.unridden,
      opacitySlider: els.unriddenOpacity,
      opacityLabel: els.unriddenOpacityLabel,
    },
    () => appearance.unriddenColor,
    (rgba) => {
      appearance.unriddenColor = rgba;
    },
    () => ctx.onAppearanceChange(),
  );

  const headPickerEls = {
    swatch: els.headSwatch,
    colorInput: els.head,
    opacitySlider: els.headOpacity,
    opacityLabel: els.headOpacityLabel,
  };

  wireColorPicker(
    headPickerEls,
    () => appearance.headColor,
    (rgba) => {
      appearance.headColor = rgba;
    },
    () => ctx.onAppearanceChange(),
  );

  const syncHeadColorUi = () => {
    els.headUseRidden.checked = appearance.headUseRiddenColor;
    els.headColorBlock.hidden = appearance.headUseRiddenColor;
  };

  els.headUseRidden.checked = appearance.headUseRiddenColor;
  syncHeadColorUi();
  els.headUseRidden.addEventListener('change', () => {
    appearance.headUseRiddenColor = els.headUseRidden.checked;
    if (!appearance.headUseRiddenColor) {
      appearance.headColor = appearance.riddenColor;
      applyColorToPickers(headPickerEls, appearance.headColor);
    }
    syncHeadColorUi();
    ctx.onAppearanceChange();
  });

  els.headToggle.addEventListener('change', () => {
    appearance.headEnabled = els.headToggle.checked;
    ctx.onAppearanceChange();
  });

  appearance.followZoom = followMapZoom(appearance.followZoom);
  els.zoom.min = String(FOLLOW_ZOOM.min);
  els.zoom.max = String(FOLLOW_ZOOM.max);
  els.zoom.step = String(FOLLOW_ZOOM.step);
  els.zoom.value = String(appearance.followZoom);
  const updateZoomLabel = () => {
    els.zoomLabel.textContent = formatFollowZoomLabel(Number(els.zoom.value));
  };
  updateZoomLabel();
  els.zoom.addEventListener('input', () => {
    appearance.followZoom = followMapZoom(Number(els.zoom.value));
    updateZoomLabel();
    ctx.onAppearanceChange();
  });

  els.cameraDamping.min = String(CAMERA_DAMPING.min);
  els.cameraDamping.max = String(CAMERA_DAMPING.max);
  els.cameraDamping.value = String(appearance.cameraDamping);
  els.cameraDampingLabel.textContent = String(appearance.cameraDamping);
  els.cameraDamping.addEventListener('input', () => {
    appearance.cameraDamping = Number(els.cameraDamping.value);
    els.cameraDampingLabel.textContent = String(appearance.cameraDamping);
    ctx.onAppearanceChange();
  });

  els.followTilt.min = String(CAMERA_TILT.min);
  els.followTilt.max = String(CAMERA_TILT.max);
  els.followTilt.step = String(CAMERA_TILT.step);
  els.followTilt.value = String(appearance.followTilt);
  els.followTiltLabel.textContent = `${appearance.followTilt}°`;
  els.followTilt.addEventListener('input', () => {
    appearance.followTilt = Number(els.followTilt.value);
    els.followTiltLabel.textContent = `${appearance.followTilt}°`;
    ctx.onAppearanceChange();
  });

  els.rotationLimit.min = String(ROTATION_LIMIT.min);
  els.rotationLimit.max = String(ROTATION_LIMIT.max);
  els.rotationLimit.step = String(ROTATION_LIMIT.step);
  els.rotationLimit.value = String(appearance.rotationLimit);
  els.rotationLimitLabel.textContent = `${appearance.rotationLimit}°/s`;
  els.rotationLimit.addEventListener('input', () => {
    appearance.rotationLimit = Number(els.rotationLimit.value);
    els.rotationLimitLabel.textContent = `${appearance.rotationLimit}°/s`;
    ctx.onAppearanceChange();
  });

  const syncRotationAngleUi = () => {
    els.rotationAngleLimitToggle.checked = appearance.rotationAngleLimitEnabled;
    els.rotationAngleRow.hidden = !appearance.rotationAngleLimitEnabled;
    els.rotationAngleMin.disabled = !appearance.rotationAngleLimitEnabled;
    els.rotationAngleMax.disabled = !appearance.rotationAngleLimitEnabled;
  };

  const syncRotationAngleLabels = () => {
    els.rotationAngleMinLabel.textContent = `${appearance.rotationAngleMin}°`;
    els.rotationAngleMaxLabel.textContent = `${appearance.rotationAngleMax}°`;
  };

  const clampRotationAngleRange = (): void => {
    if (appearance.rotationAngleMin > appearance.rotationAngleMax) {
      appearance.rotationAngleMax = appearance.rotationAngleMin;
      els.rotationAngleMax.value = String(appearance.rotationAngleMax);
    }
  };

  els.rotationAngleMin.min = String(ROTATION_ANGLE.min);
  els.rotationAngleMin.max = String(ROTATION_ANGLE.max);
  els.rotationAngleMin.step = String(ROTATION_ANGLE.step);
  els.rotationAngleMin.value = String(appearance.rotationAngleMin);
  els.rotationAngleMax.min = String(ROTATION_ANGLE.min);
  els.rotationAngleMax.max = String(ROTATION_ANGLE.max);
  els.rotationAngleMax.step = String(ROTATION_ANGLE.step);
  els.rotationAngleMax.value = String(appearance.rotationAngleMax);
  syncRotationAngleLabels();
  syncRotationAngleUi();

  els.rotationAngleLimitToggle.addEventListener('change', () => {
    appearance.rotationAngleLimitEnabled = els.rotationAngleLimitToggle.checked;
    syncRotationAngleUi();
    ctx.onAppearanceChange();
  });

  els.rotationAngleMin.addEventListener('input', () => {
    appearance.rotationAngleMin = Number(els.rotationAngleMin.value);
    clampRotationAngleRange();
    syncRotationAngleLabels();
    ctx.onAppearanceChange();
  });

  els.rotationAngleMax.addEventListener('input', () => {
    appearance.rotationAngleMax = Number(els.rotationAngleMax.value);
    clampRotationAngleRange();
    syncRotationAngleLabels();
    ctx.onAppearanceChange();
  });

  const syncTerrainUi = () => {
    const on = appearance.terrainEnabled;
    els.terrainToggle.checked = on;
    els.terrainExaggerationRow.hidden = !on;
    els.terrainExaggeration.disabled = !on;
  };

  const updateTerrainExaggerationLabel = () => {
    els.terrainExaggerationLabel.textContent = `${appearance.terrainExaggeration.toFixed(1)}×`;
  };

  els.terrainToggle.checked = appearance.terrainEnabled;
  els.terrainExaggeration.min = String(TERRAIN.exaggerationMin);
  els.terrainExaggeration.max = String(TERRAIN.exaggerationMax);
  els.terrainExaggeration.step = String(TERRAIN.exaggerationStep);
  els.terrainExaggeration.value = String(appearance.terrainExaggeration);
  updateTerrainExaggerationLabel();
  syncTerrainUi();

  els.terrainToggle.addEventListener('change', () => {
    appearance.terrainEnabled = els.terrainToggle.checked;
    syncTerrainUi();
    ctx.onAppearanceChange();
  });

  els.terrainExaggeration.addEventListener('input', () => {
    appearance.terrainExaggeration = Number(els.terrainExaggeration.value);
    updateTerrainExaggerationLabel();
    ctx.onAppearanceChange();
  });

  const syncFromState = () => {
    els.loop.checked = playback.loop;

    els.speedIntro.value = String(playback.phaseSpeed.intro);
    els.speedIntroLabel.textContent = `${playback.phaseSpeed.intro}×`;
    els.speedFollow.value = String(playback.phaseSpeed.follow);
    els.speedFollowLabel.textContent = `${playback.phaseSpeed.follow}×`;
    els.speedOutro.value = String(playback.phaseSpeed.outro);
    els.speedOutroLabel.textContent = `${playback.phaseSpeed.outro}×`;

    applyColorToPickers(
      {
        swatch: els.riddenSwatch,
        colorInput: els.ridden,
        opacitySlider: els.riddenOpacity,
        opacityLabel: els.riddenOpacityLabel,
      },
      appearance.riddenColor,
    );
    applyColorToPickers(
      {
        swatch: els.unriddenSwatch,
        colorInput: els.unridden,
        opacitySlider: els.unriddenOpacity,
        opacityLabel: els.unriddenOpacityLabel,
      },
      appearance.unriddenColor,
    );
    applyColorToPickers(headPickerEls, appearance.headColor);

    els.headToggle.checked = appearance.headEnabled;
    syncHeadColorUi();

    appearance.followZoom = followMapZoom(appearance.followZoom);
    els.zoom.value = String(appearance.followZoom);
    updateZoomLabel();

    els.followTilt.value = String(appearance.followTilt);
    els.followTiltLabel.textContent = `${appearance.followTilt}°`;

    els.cameraDamping.value = String(appearance.cameraDamping);
    els.cameraDampingLabel.textContent = String(appearance.cameraDamping);

    els.rotationLimit.value = String(appearance.rotationLimit);
    els.rotationLimitLabel.textContent = `${appearance.rotationLimit}°/s`;

    els.rotationAngleMin.value = String(appearance.rotationAngleMin);
    els.rotationAngleMax.value = String(appearance.rotationAngleMax);
    syncRotationAngleLabels();
    syncRotationAngleUi();

    els.terrainExaggeration.value = String(appearance.terrainExaggeration);
    updateTerrainExaggerationLabel();
    syncTerrainUi();
  };

  return { syncFromState };
}

export function wireStartViewZoom(
  slider: HTMLInputElement,
  label: HTMLElement,
  appearance: AppearanceSettings,
  onChange: () => void,
): void {
  slider.min = String(START_VIEW_ZOOM.min);
  slider.max = String(START_VIEW_ZOOM.max);
  slider.step = '0.1';
  slider.value = String(appearance.startView.zoom);
  label.textContent = appearance.startView.zoom.toFixed(1);

  slider.addEventListener('input', () => {
    appearance.startView.zoom = Number(slider.value);
    label.textContent = appearance.startView.zoom.toFixed(1);
    onChange();
  });
}

export function wireKeyboard(handlers: {
  togglePlayPause: () => void;
  restart: () => void;
  toggleLoop: () => void;
}): void {
  window.addEventListener('keydown', (e) => {
    if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
    switch (e.code) {
      case 'Space':
        e.preventDefault();
        handlers.togglePlayPause();
        break;
      case 'KeyR':
        handlers.restart();
        break;
      case 'KeyL':
        handlers.toggleLoop();
        break;
    }
  });
}

export function togglePlayPause(ctx: ControlsContext): void {
  const { playback, clock } = ctx;
  if (playback.phase === 'idle' || playback.phase === 'complete') {
    startPlayback(playback);
    startClock(clock);
    ctx.onTransportChange();
  } else if (playback.paused) {
    resumePlayback(playback);
    resumeClock(clock);
    ctx.onTransportChange();
  } else {
    pausePlayback(playback);
    pauseClock(clock);
    ctx.onTransportChange();
  }
}

export function doRestart(ctx: ControlsContext): void {
  restartPlayback(ctx.playback);
  resetClock(ctx.clock);
  startClock(ctx.clock);
  ctx.onTransportChange();
}

export function doStopIdle(ctx: ControlsContext): void {
  stopToIdle(ctx.playback);
  resetClock(ctx.clock);
  ctx.onTransportChange();
}
