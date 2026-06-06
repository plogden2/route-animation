import { describe, expect, it } from 'vitest';
import { downsampleCoords } from '../../src/gpx/coords';

describe('downsampleCoords', () => {
  it('keeps endpoints when downsampling', () => {
    const coords: [number, number][] = Array.from({ length: 100 }, (_, i) => [i, i]);
    const { coords: out, sourceIndices } = downsampleCoords(coords, 10);
    expect(out.length).toBeLessThanOrEqual(11);
    expect(out[0]).toEqual([0, 0]);
    expect(out[out.length - 1]).toEqual([99, 99]);
    expect(sourceIndices[0]).toBe(0);
    expect(sourceIndices[sourceIndices.length - 1]).toBe(99);
  });
});
