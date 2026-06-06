export interface PlaybackClock {
  paused: boolean;
  startedAt: number;
  pausedAccumMs: number;
  pauseStartedAt: number;
}

export function createClock(): PlaybackClock {
  return {
    paused: true,
    startedAt: 0,
    pausedAccumMs: 0,
    pauseStartedAt: 0,
  };
}

export function startClock(clock: PlaybackClock, now = performance.now()): void {
  clock.paused = false;
  clock.startedAt = now;
  clock.pausedAccumMs = 0;
}

export function pauseClock(clock: PlaybackClock, now = performance.now()): void {
  if (clock.paused) return;
  clock.paused = true;
  clock.pauseStartedAt = now;
}

export function resumeClock(clock: PlaybackClock, now = performance.now()): void {
  if (!clock.paused) return;
  clock.pausedAccumMs += now - clock.pauseStartedAt;
  clock.paused = false;
}

export function resetClock(clock: PlaybackClock, now = performance.now()): void {
  clock.paused = true;
  clock.startedAt = now;
  clock.pausedAccumMs = 0;
  clock.pauseStartedAt = 0;
}

/** Elapsed wall-clock seconds in the current phase. */
export function phaseElapsedS(clock: PlaybackClock, phaseStartedAt: number, now = performance.now()): number {
  if (clock.paused) {
    const effectiveEnd = clock.pauseStartedAt;
    const rawMs = effectiveEnd - phaseStartedAt - clock.pausedAccumMs;
    return Math.max(0, rawMs / 1000);
  }
  const rawMs = now - phaseStartedAt - clock.pausedAccumMs;
  return Math.max(0, rawMs / 1000);
}
