import mapboxgl from 'mapbox-gl';
import type { StartView } from '../types';

let suppressMoveEndUntil = 0;

export function applyStartView(map: mapboxgl.Map, startView: StartView): void {
  suppressMoveEndUntil = performance.now() + 150;
  map.jumpTo({
    center: startView.center,
    zoom: startView.zoom,
    bearing: 0,
    pitch: 0,
  });
}

export function captureStartViewFromMap(map: mapboxgl.Map): StartView {
  const c = map.getCenter();
  return { center: [c.lng, c.lat], zoom: map.getZoom() };
}

function viewsEqual(a: StartView, b: StartView): boolean {
  const dz = Math.abs(a.zoom - b.zoom);
  const dlng = Math.abs(a.center[0] - b.center[0]);
  const dlat = Math.abs(a.center[1] - b.center[1]);
  return dz < 0.01 && dlng < 1e-6 && dlat < 1e-6;
}

export function bindStartViewPan(
  map: mapboxgl.Map,
  canEdit: () => boolean,
  onPan: (view: StartView) => void,
  onClick: (view: StartView) => void,
): () => void {
  const handleClick = (e: mapboxgl.MapMouseEvent) => {
    if (!canEdit()) return;
    onClick({ center: [e.lngLat.lng, e.lngLat.lat], zoom: map.getZoom() });
  };
  const handleMoveEnd = () => {
    if (!canEdit() || performance.now() < suppressMoveEndUntil) return;
    onPan(captureStartViewFromMap(map));
  };
  map.on('click', handleClick);
  map.on('moveend', handleMoveEnd);
  return () => {
    map.off('click', handleClick);
    map.off('moveend', handleMoveEnd);
  };
}

/** After fitBounds, capture the map's center and zoom as the default opening view. */
export function waitForStartViewAfterFit(
  map: mapboxgl.Map,
  onReady: (view: StartView) => void,
): void {
  suppressMoveEndUntil = performance.now() + 500;
  map.once('idle', () => onReady(captureStartViewFromMap(map)));
}

export { viewsEqual };
