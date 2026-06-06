import mapboxgl from 'mapbox-gl';
import { coordinateAtDistance } from '../animation/progress';
import { effectiveHeadColor, opaqueColor } from '../ui/color';
import { boundsFromCoordinates } from './bounds';
import type { AppearanceSettings, Route } from '../types';

const ROUTE_SOURCE = 'route-line';
const ROUTE_LAYER = 'route-gradient';
const HEAD_SOURCE = 'route-head';
const HEAD_LAYER = 'route-head-layer';

export class RouteLayers {
  private map: mapboxgl.Map;
  private ready = false;

  constructor(map: mapboxgl.Map) {
    this.map = map;
    if (map.isStyleLoaded()) this.setup();
    else map.on('load', () => this.setup());
  }

  /** Re-add sources/layers after map.setStyle(). */
  reinstallAfterStyleLoad(
    route: Route | null,
    appearance: AppearanceSettings,
    progressM: number,
  ): void {
    this.ready = false;
    const run = () => {
      this.setup();
      if (route) {
        this.setRoute(route);
        this.setAppearance(appearance, route, progressM);
      }
    };
    if (this.map.isStyleLoaded()) run();
    else this.map.once('style.load', run);
  }

  private setup(): void {
    if (this.ready) return;
    this.map.addSource(ROUTE_SOURCE, {
      type: 'geojson',
      data: { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [] } },
      lineMetrics: true,
    });

    this.map.addLayer({
      id: ROUTE_LAYER,
      type: 'line',
      source: ROUTE_SOURCE,
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: {
        'line-width': 5,
        'line-gradient': [
          'step',
          ['line-progress'],
          '#667085',
          0,
          '#00d4aa',
        ],
      },
    });

    this.map.addSource(HEAD_SOURCE, {
      type: 'geojson',
      data: { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [0, 0] } },
    });

    this.map.addLayer({
      id: HEAD_LAYER,
      type: 'circle',
      source: HEAD_SOURCE,
      paint: {
        'circle-radius': 8,
        'circle-color': '#ffffff',
        'circle-stroke-width': 2,
        'circle-stroke-color': '#00d4aa',
      },
    });

    this.ready = true;
  }

  setRoute(route: Route | null): void {
    if (!this.map.getSource(ROUTE_SOURCE)) return;
    const data = route
      ? { type: 'Feature' as const, properties: {}, geometry: route.geojson }
      : { type: 'Feature' as const, properties: {}, geometry: { type: 'LineString' as const, coordinates: [] } };
    (this.map.getSource(ROUTE_SOURCE) as mapboxgl.GeoJSONSource).setData(data);
  }

  updateProgress(appearance: AppearanceSettings, route: Route, progressM: number): void {
    if (!this.map.getLayer(ROUTE_LAYER)) return;
    const norm = route.totalMeters > 0 ? progressM / route.totalMeters : 0;
    const p = Math.max(0, Math.min(1, norm));

    this.map.setPaintProperty(ROUTE_LAYER, 'line-gradient', [
      'step',
      ['line-progress'],
      appearance.riddenColor,
      p,
      appearance.unriddenColor,
    ]);

    if (appearance.headEnabled && route.totalMeters > 0) {
      const head = coordinateAtDistance(route, progressM);
      (this.map.getSource(HEAD_SOURCE) as mapboxgl.GeoJSONSource).setData({
        type: 'Feature',
        properties: {},
        geometry: { type: 'Point', coordinates: head },
      });
      const headColor = effectiveHeadColor(appearance);
      this.map.setPaintProperty(HEAD_LAYER, 'circle-color', headColor);
      this.map.setPaintProperty(HEAD_LAYER, 'circle-stroke-color', opaqueColor(headColor));
      this.map.setLayoutProperty(HEAD_LAYER, 'visibility', 'visible');
    } else {
      this.map.setLayoutProperty(HEAD_LAYER, 'visibility', 'none');
    }
  }

  setAppearance(appearance: AppearanceSettings, route: Route | null, progressM: number): void {
    if (route) this.updateProgress(appearance, route, progressM);
  }

  setHeadVisible(enabled: boolean): void {
    if (!this.map.getLayer(HEAD_LAYER)) return;
    this.map.setLayoutProperty(HEAD_LAYER, 'visibility', enabled ? 'visible' : 'none');
  }

  fitRoute(route: Route): void {
    this.map.fitBounds(boundsFromCoordinates(route.coordinates), {
      padding: 60,
      maxZoom: 15,
      duration: 0,
    });
  }
}
