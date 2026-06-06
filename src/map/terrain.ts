import mapboxgl from 'mapbox-gl';

const TERRAIN_SOURCE = 'mapbox-dem';

export function applyTerrain(
  map: mapboxgl.Map,
  enabled: boolean,
  exaggeration: number,
): void {
  const run = () => {
    if (enabled) {
      if (!map.getSource(TERRAIN_SOURCE)) {
        map.addSource(TERRAIN_SOURCE, {
          type: 'raster-dem',
          url: 'mapbox://mapbox.mapbox-terrain-dem-v1',
          tileSize: 512,
          maxzoom: 14,
        });
      }
      map.setTerrain({ source: TERRAIN_SOURCE, exaggeration });
    } else if (map.getTerrain()) {
      map.setTerrain(null);
    }
  };

  if (map.isStyleLoaded()) run();
  else map.once('style.load', run);
}
