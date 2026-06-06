import { describe, expect, it } from 'vitest';
import { followMapZoom, FOLLOW_ZOOM, normalizeFollowZoom } from '../../src/config';

describe('followMapZoom', () => {
  it('defaults to z11', () => {
    expect(followMapZoom(FOLLOW_ZOOM.default)).toBe(11);
  });

  it('clamps out-of-range map zoom values', () => {
    expect(followMapZoom(3.5)).toBe(FOLLOW_ZOOM.min);
    expect(followMapZoom(20.5)).toBe(FOLLOW_ZOOM.max);
  });

  it('migrates legacy 0–100 slider values', () => {
    expect(normalizeFollowZoom(0)).toBe(FOLLOW_ZOOM.min);
    expect(normalizeFollowZoom(100)).toBe(FOLLOW_ZOOM.max);
    expect(normalizeFollowZoom(76)).toBeCloseTo(14.88, 1);
  });
});
