import { describe, expect, it } from 'vitest';
import {
  CameraSmoother,
  lerpBearing,
  shortestBearingDelta,
  smoothAlpha,
} from '../../src/animation/camera-smooth';

describe('lerpBearing', () => {
  it('takes the short arc across 0°', () => {
    expect(lerpBearing(350, 10, 0.5)).toBeCloseTo(0, 5);
  });
});

describe('smoothAlpha', () => {
  it('increases with damping', () => {
    expect(smoothAlpha(80, 1, 1 / 60)).toBeGreaterThan(smoothAlpha(20, 1, 1 / 60));
  });

  it('decreases with faster follow speed', () => {
    expect(smoothAlpha(70, 4, 1 / 60)).toBeLessThan(smoothAlpha(70, 1, 1 / 60));
  });
});

describe('CameraSmoother', () => {
  const baseParams = {
    followSpeed: 1,
    rotationLimitDegPerSec: 360,
    dt: 1 / 60,
  };

  it('snaps pan to the target center', () => {
    const smoother = new CameraSmoother();
    const start = {
      center: [0, 0] as [number, number],
      zoom: 12,
      bearing: 0,
      pitch: 55,
    };
    smoother.reset(start);

    const moved = { ...start, center: [0.05, 0.05] as [number, number] };
    const out = smoother.step(moved, { damping: 90, ...baseParams });

    expect(out.center[0]).toBe(moved.center[0]);
    expect(out.center[1]).toBe(moved.center[1]);
  });

  it('lags pitch when damped', () => {
    const smoother = new CameraSmoother();
    const start = {
      center: [0, 0] as [number, number],
      zoom: 12,
      bearing: 0,
      pitch: 0,
    };
    smoother.reset(start);

    const tilted = { ...start, pitch: 60 };
    const out = smoother.step(tilted, { damping: 90, ...baseParams });

    expect(out.pitch).toBeGreaterThan(0);
    expect(out.pitch).toBeLessThan(60);
  });

  it('limits bearing change per step', () => {
    const smoother = new CameraSmoother();
    smoother.reset({
      center: [0, 0],
      zoom: 12,
      bearing: 0,
      pitch: 55,
    });

    const out = smoother.step(
      { center: [0, 0], zoom: 12, bearing: 90, pitch: 55 },
      { damping: 0, followSpeed: 1, rotationLimitDegPerSec: 60, dt: 1 },
    );

    expect(Math.abs(shortestBearingDelta(0, out.bearing))).toBeLessThanOrEqual(60);
  });
});
