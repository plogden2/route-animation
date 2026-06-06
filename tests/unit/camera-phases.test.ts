import { describe, expect, it } from 'vitest';
import { createPlaybackState, getPhaseDurationS, updateSequencer } from '../../src/animation/sequencer';
import { createClock, startClock } from '../../src/animation/clock';
import type { Route } from '../../src/types';

const route: Route = {
  coordinates: [[0, 0], [0.01, 0.01]],
  cumulativeMeters: [0, 1000],
  totalMeters: 1000,
  segments: [{ startM: 0, endM: 1000, durationS: 10 }],
  geojson: { type: 'LineString', coordinates: [[0, 0], [0.01, 0.01]] },
};

describe('sequencer phases', () => {
  it('transitions intro_open to intro_zoom after duration', () => {
    const state = createPlaybackState();
    state.phase = 'intro_open';
    state.phaseStartedAt = 0;
    const clock = createClock();
    startClock(clock, 0);

    const update = updateSequencer(state, clock, route, 3000);
    expect(update.phase).toBe('intro_zoom_to_geo_start');
  });

  it('reports follow phase duration scaled by follow speed', () => {
    const slow = getPhaseDurationS('follow', { intro: 1, follow: 1, outro: 1 });
    const fast = getPhaseDurationS('follow', { intro: 1, follow: 2, outro: 1 });
    expect(fast).toBeLessThan(slow);
  });
});
