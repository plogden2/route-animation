import type { LineString, Position } from 'geojson';
import { MAX_VERTICES } from '../config';
import { downsampleCoords, haversineM } from './coords';
import type { GpxTrack, Route, RouteSegment } from '../types';

const LARGE_TRACK_POINTS = 5000;

export { downsampleCoords } from './coords';

function buildCumulativeMeters(coords: [number, number][]): number[] {
  const cumulative: number[] = [0];
  for (let i = 1; i < coords.length; i++) {
    cumulative.push(cumulative[i - 1] + haversineM(coords[i - 1], coords[i]));
  }
  return cumulative;
}

function buildUniformSegments(cumulative: number[]): RouteSegment[] {
  const total = cumulative[cumulative.length - 1] ?? 0;
  if (total <= 0) return [];
  return [{ startM: 0, endM: total, durationS: 1 }];
}

function buildSegmentsFromSampledTimes(
  coords: [number, number][],
  cumulative: number[],
  doc: Document,
  trackIndex: number,
  sourceIndices: number[],
): RouteSegment[] {
  const trks = doc.getElementsByTagName('trk');
  const trk = trks[trackIndex];
  if (!trk) return buildUniformSegments(cumulative);

  const pts = trk.getElementsByTagName('trkpt');
  const times = sourceIndices.map((i) => {
    const pt = pts[i];
    const t = pt?.getElementsByTagName('time')[0]?.textContent?.trim();
    return t ? new Date(t) : null;
  });

  if (times.length < 2 || times.some((t) => !t)) {
    return buildUniformSegments(cumulative);
  }

  const segments: RouteSegment[] = [];
  for (let i = 1; i < coords.length; i++) {
    const dt = (times[i]!.getTime() - times[i - 1]!.getTime()) / 1000;
    segments.push({
      startM: cumulative[i - 1],
      endM: cumulative[i],
      durationS: Math.max(dt, 0.001),
    });
  }
  return segments;
}

export function buildRouteFromGpx(raw: ArrayBuffer, track: GpxTrack): Route {
  const coordsSource = track.coordinates;
  if (!coordsSource || coordsSource.length < 2) {
    throw new Error('Track has insufficient points');
  }

  const originalCount = track.pointCount;
  const sampled =
    coordsSource.length > MAX_VERTICES
      ? downsampleCoords(coordsSource, MAX_VERTICES)
      : {
          coords: coordsSource,
          sourceIndices: Array.from({ length: coordsSource.length }, (_, i) => i),
        };
  const coords = sampled.coords;

  if (coords.length < 2) {
    throw new Error('Track has insufficient points after simplification');
  }

  const cumulative = buildCumulativeMeters(coords);
  const totalMeters = cumulative[cumulative.length - 1] ?? 0;

  let segments: RouteSegment[];
  if (originalCount > LARGE_TRACK_POINTS) {
    segments = buildUniformSegments(cumulative);
  } else {
    const text = new TextDecoder().decode(raw);
    const doc = new DOMParser().parseFromString(text, 'application/xml');
    segments = buildSegmentsFromSampledTimes(
      coords,
      cumulative,
      doc,
      Number(track.id),
      sampled.sourceIndices,
    );
  }

  const geojson: LineString = {
    type: 'LineString',
    coordinates: coords as Position[],
  };

  return { coordinates: coords, cumulativeMeters: cumulative, totalMeters, segments, geojson };
}

export function buildRouteForTrack(gpxRaw: ArrayBuffer, track: GpxTrack): GpxTrack {
  const route = buildRouteFromGpx(gpxRaw, track);
  return { ...track, route };
}
