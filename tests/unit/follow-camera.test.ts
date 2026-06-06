import { describe, expect, it } from 'vitest';
import { followCenterAtProgress } from '../../src/animation/camera-program';
import { followCameraOffsetMeters } from '../../src/config';
import { coordinateAtDistance } from '../../src/animation/progress';
import type { Route } from '../../src/types';

const route: Route = {
  coordinates: [
    [0, 0],
    [0, 0.01],
  ],
  cumulativeMeters: [0, 1111],
  totalMeters: 1111,
  segments: [{ startM: 0, endM: 1111, durationS: 10 }],
  geojson: { type: 'LineString', coordinates: [[0, 0], [0, 0.01]] },
};

describe('follow camera offset', () => {
  it('keeps center on the head when pitch is zero', () => {
    const head = coordinateAtDistance(route, 500);
    const center = followCenterAtProgress(route, 500, 0, 11);
    expect(center[0]).toBeCloseTo(head[0], 6);
    expect(center[1]).toBeCloseTo(head[1], 6);
  });

  it('offsets center behind the head along the route when tilted', () => {
    const pitch = 55;
    const zoom = 11;
    const center = followCenterAtProgress(route, 500, pitch, zoom);
    const expected = coordinateAtDistance(route, 500 - followCameraOffsetMeters(pitch, zoom));
    expect(center[0]).toBeCloseTo(expected[0], 6);
    expect(center[1]).toBeCloseTo(expected[1], 6);
    expect(center[1]).toBeLessThan(coordinateAtDistance(route, 500)[1]);
  });

  it('scales offset down at higher zoom', () => {
    expect(followCameraOffsetMeters(60, 13)).toBeLessThan(followCameraOffsetMeters(60, 11));
  });
});
