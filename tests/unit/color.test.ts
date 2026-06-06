import { describe, expect, it } from 'vitest';
import { effectiveHeadColor, parseColorForPickers, rgbaFromHexAndOpacity } from '../../src/ui/color';

describe('color utils', () => {
  it('builds rgba from hex and opacity', () => {
    expect(rgbaFromHexAndOpacity('#00d4aa', 50)).toBe('rgba(0, 212, 170, 0.5)');
  });

  it('parses rgba back to pickers', () => {
    expect(parseColorForPickers('rgba(0, 212, 170, 0.25)')).toEqual({
      hex: '#00d4aa',
      opacityPercent: 25,
    });
  });

  it('treats hex as fully opaque', () => {
    expect(parseColorForPickers('#667085')).toEqual({
      hex: '#667085',
      opacityPercent: 100,
    });
  });

  it('uses ridden color for head when linked', () => {
    expect(
      effectiveHeadColor({
        riddenColor: 'rgba(0, 212, 170, 1)',
        unriddenColor: '#667085',
        headEnabled: true,
        headUseRiddenColor: true,
        headColor: '#ffffff',
        followZoom: 11,
        terrainEnabled: false,
        terrainExaggeration: 1.5,
        cameraDamping: 70,
        followTilt: 55,
        rotationLimit: 120,
        rotationAngleLimitEnabled: false,
        rotationAngleMin: 90,
        rotationAngleMax: 270,
        startView: { center: [0, 0], zoom: 12 },
      }),
    ).toBe('rgba(0, 212, 170, 1)');
  });

  it('parses 8-digit hex alpha', () => {
    expect(parseColorForPickers('#00d4aa80')).toEqual({
      hex: '#00d4aa',
      opacityPercent: 50,
    });
  });
});
