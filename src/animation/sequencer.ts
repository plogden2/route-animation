import { DEFAULT_PHASE_SPEED, phaseDurations } from '../config';
import type { AnimationPhase, PlaybackState, Route } from '../types';
import type { PlaybackClock } from './clock';
import { phaseElapsedS } from './clock';
import { distanceAfterElapsed } from './progress';

export function createPlaybackState(): PlaybackState {
  return {
    phase: 'idle',
    playing: false,
    paused: true,
    loop: false,
    phaseSpeed: { ...DEFAULT_PHASE_SPEED },
    progressM: 0,
    phaseStartedAt: 0,
    phaseProgress: 0,
  };
}

export function startPlayback(state: PlaybackState, now = performance.now()): void {
  state.playing = true;
  state.paused = false;
  state.phase = 'intro_open';
  state.phaseStartedAt = now;
  state.phaseProgress = 0;
}

export function restartPlayback(state: PlaybackState, now = performance.now()): void {
  state.progressM = 0;
  state.phase = 'intro_open';
  state.playing = true;
  state.paused = false;
  state.phaseStartedAt = now;
  state.phaseProgress = 0;
}

export function pausePlayback(state: PlaybackState): void {
  state.paused = true;
}

export function resumePlayback(state: PlaybackState): void {
  state.paused = false;
}

export function stopToIdle(state: PlaybackState): void {
  state.phase = 'idle';
  state.playing = false;
  state.paused = true;
  state.progressM = 0;
  state.phaseProgress = 0;
}

export interface SequencerUpdate {
  phase: AnimationPhase;
  phaseProgress: number;
  progressM: number;
  complete: boolean;
}

export function updateSequencer(
  state: PlaybackState,
  clock: PlaybackClock,
  route: Route,
  now = performance.now(),
): SequencerUpdate {
  const durations = phaseDurations(state.phaseSpeed);
  const elapsed = phaseElapsedS(clock, state.phaseStartedAt, now);

  let { phase } = state;
  let phaseProgress = 0;
  let progressM = state.progressM;

  const transition = (next: AnimationPhase) => {
    phase = next;
    state.phase = next;
    state.phaseStartedAt = now;
    state.phaseProgress = 0;
  };

  switch (phase) {
    case 'intro_open': {
      phaseProgress = Math.min(1, elapsed / durations.introOpenS);
      if (elapsed >= durations.introOpenS) transition('intro_zoom_to_geo_start');
      break;
    }
    case 'intro_zoom_to_geo_start': {
      phaseProgress = Math.min(1, elapsed / durations.introZoomS);
      if (elapsed >= durations.introZoomS) {
        progressM = 0;
        state.progressM = 0;
        transition('follow');
      }
      break;
    }
    case 'follow': {
      progressM = distanceAfterElapsed(route, 0, elapsed, durations.mainFollowS);
      state.progressM = progressM;
      phaseProgress = Math.min(1, progressM / Math.max(route.totalMeters, 0.001));
      if (progressM >= route.totalMeters - 0.5) {
        transition('outro_zoom');
      }
      break;
    }
    case 'outro_zoom': {
      phaseProgress = Math.min(1, elapsed / durations.outroZoomS);
      progressM = route.totalMeters;
      state.progressM = progressM;
      if (elapsed >= durations.outroZoomS) transition('hold');
      break;
    }
    case 'hold': {
      phaseProgress = Math.min(1, elapsed / durations.holdS);
      if (elapsed >= durations.holdS) {
        if (state.loop) {
          progressM = 0;
          state.progressM = 0;
          transition('intro_open');
        } else {
          transition('complete');
        }
      }
      break;
    }
    case 'complete':
      phaseProgress = 1;
      break;
    default:
      break;
  }

  state.phaseProgress = phaseProgress;
  return {
    phase: state.phase,
    phaseProgress,
    progressM,
    complete: state.phase === 'complete',
  };
}

export function getPhaseDurationS(
  phase: AnimationPhase,
  phaseSpeed: PlaybackState['phaseSpeed'],
): number {
  const d = phaseDurations(phaseSpeed);
  switch (phase) {
    case 'intro_open':
      return d.introOpenS;
    case 'intro_zoom_to_geo_start':
      return d.introZoomS;
    case 'follow':
      return d.mainFollowS;
    case 'outro_zoom':
      return d.outroZoomS;
    case 'hold':
      return d.holdS;
    default:
      return 0;
  }
}
