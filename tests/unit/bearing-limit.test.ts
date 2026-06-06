import { describe, expect, it } from 'vitest';
import { clampBearingToArc } from '../../src/animation/bearing-limit';

describe('clampBearingToArc', () => {
  it('clamps to inclusive min–max arc (e.g. 90–270)', () => {
    expect(clampBearingToArc(0, 90, 270)).toBe(90);
    expect(clampBearingToArc(180, 90, 270)).toBe(180);
    expect(clampBearingToArc(300, 90, 270)).toBe(270);
  });

  it('leaves bearing inside the arc unchanged', () => {
    expect(clampBearingToArc(135, 90, 270)).toBe(135);
  });

  it('fixes bearing north-up when min and max are both 0', () => {
    expect(clampBearingToArc(180, 0, 0)).toBe(0);
    expect(clampBearingToArc(45, 0, 0)).toBe(0);
  });

  it('fixes bearing at a single angle when min equals max', () => {
    expect(clampBearingToArc(10, 90, 90)).toBe(90);
  });
});
