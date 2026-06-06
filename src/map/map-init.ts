import mapboxgl from 'mapbox-gl';
import { getMapboxToken } from '../config';
import { DEFAULT_MAP_STYLE } from './map-style';

export function createMap(container: HTMLElement, styleUrl = DEFAULT_MAP_STYLE): mapboxgl.Map | null {
  const token = getMapboxToken();
  if (!token) return null;

  mapboxgl.accessToken = token;
  return new mapboxgl.Map({
    container,
    style: styleUrl,
    center: [-122.4194, 37.7749],
    zoom: 12,
    pitch: 0,
    bearing: 0,
    keyboard: false,
    antialias: true,
    preserveDrawingBuffer: true,
  });
}

export function showTokenError(container: HTMLElement): void {
  container.innerHTML = `
    <div style="padding:2rem;color:#f87171;font-family:system-ui,sans-serif;">
      <h2>Mapbox token required</h2>
      <p>Set <code>VITE_MAPBOX_TOKEN</code> in a <code>.env</code> file (see <code>.env.example</code>).</p>
    </div>
  `;
}
