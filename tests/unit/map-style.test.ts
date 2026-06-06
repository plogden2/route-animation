import { describe, expect, it } from 'vitest';
import { normalizeMapStyleUrl } from '../../src/map/map-style';

describe('normalizeMapStyleUrl', () => {
  it('accepts mapbox:// style URLs', () => {
    expect(normalizeMapStyleUrl('mapbox://styles/mapbox/outdoors-v12')).toBe(
      'mapbox://styles/mapbox/outdoors-v12',
    );
  });

  it('normalizes api.mapbox.com style URLs', () => {
    expect(
      normalizeMapStyleUrl(
        'https://api.mapbox.com/styles/v1/myuser/clxyz123?access_token=pk.test',
      ),
    ).toBe('mapbox://styles/myuser/clxyz123');
  });

  it('rejects invalid URLs', () => {
    expect(normalizeMapStyleUrl('https://example.com/style')).toBeNull();
  });
});
