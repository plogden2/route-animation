import { describe, expect, it } from 'vitest';
import { coordinateAtDistance, distanceAfterElapsed, percentFromDistance } from '../../src/animation/progress';
import type { Route } from '../../src/types';

const route: Route = {
  coordinates: [
    [-122.4194, 37.7749],
    [-122.418, 37.7755],
    [-122.417, 37.7765],
  ],
  cumulativeMeters: [0, 150, 320],
  totalMeters: 320,
  segments: [
    { startM: 0, endM: 150, durationS: 1 },
    { startM: 150, endM: 320, durationS: 1 },
  ],
  geojson: {
    type: 'LineString',
    coordinates: [
      [-122.4194, 37.7749],
      [-122.418, 37.7755],
      [-122.417, 37.7765],
    ],
  },
};

describe('progress', () => {
  it('returns coordinate at distance', () => {
    const c = coordinateAtDistance(route, 0);
    expect(c[0]).toBeCloseTo(-122.4194, 3);
    expect(c[1]).toBeCloseTo(37.7749, 3);
  });

  it('maps elapsed time with uniform fallback', () => {
    const uniformRoute: Route = { ...route, segments: [] };
    const d = distanceAfterElapsed(uniformRoute, 0, 5, 10);
    expect(d).toBeCloseTo(160, 0);
  });

  it('computes percent from distance', () => {
    expect(percentFromDistance(160, 320)).toBe(50);
  });
});
