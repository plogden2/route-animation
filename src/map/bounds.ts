import mapboxgl from 'mapbox-gl';

/** Build LngLatBounds without extending every vertex (avoids stack issues on long routes). */
export function boundsFromCoordinates(coords: [number, number][]): mapboxgl.LngLatBounds {
  if (coords.length === 0) {
    return new mapboxgl.LngLatBounds([-180, -85], [180, 85]);
  }
  const bounds = new mapboxgl.LngLatBounds(coords[0], coords[0]);
  const step = Math.max(1, Math.floor(coords.length / 400));
  for (let i = 0; i < coords.length; i += step) {
    bounds.extend(coords[i]);
  }
  const last = coords[coords.length - 1];
  bounds.extend(last);
  return bounds;
}
