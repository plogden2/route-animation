import { gpx } from '@tmcw/togeojson';
import type { Feature, FeatureCollection, LineString, MultiLineString } from 'geojson';
import { coordsFromPositions } from './coords';
import type { GpxFile, GpxTrack } from '../types';

export class GpxParseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'GpxParseError';
  }
}

function getTrackName(feature: Feature, index: number): string {
  const props = feature.properties ?? {};
  const name = props.name ?? props.trk_name;
  if (typeof name === 'string' && name.trim()) return name.trim();
  return `Track ${index + 1}`;
}

function lineStringsFromFeature(feature: Feature): LineString[] {
  const g = feature.geometry;
  if (!g) return [];
  if (g.type === 'LineString' && g.coordinates.length >= 2) {
    return [g];
  }
  if (g.type === 'MultiLineString') {
    return (g as MultiLineString).coordinates
      .filter((ring) => ring.length >= 2)
      .map((coordinates) => ({ type: 'LineString' as const, coordinates }));
  }
  return [];
}

export function parseGpxBuffer(buffer: ArrayBuffer, filename: string): GpxFile {
  const text = new TextDecoder().decode(buffer);
  if (!text.trim()) {
    throw new GpxParseError('File is empty');
  }

  if (typeof DOMParser === 'undefined') {
    throw new GpxParseError('XML parser not available');
  }

  const doc = new DOMParser().parseFromString(text, 'application/xml');

  if (doc.querySelector('parsererror')) {
    throw new GpxParseError('Invalid GPX XML');
  }

  const geojson = gpx(doc) as FeatureCollection;
  const tracks: GpxTrack[] = [];
  let featureIndex = 0;

  for (const feature of geojson.features) {
    for (const line of lineStringsFromFeature(feature)) {
      const { coordinates, pointCount } = coordsFromPositions(line.coordinates);
      if (coordinates.length < 2) continue;
      tracks.push({
        id: String(featureIndex),
        name: getTrackName(feature, featureIndex),
        pointCount,
        coordinates,
        route: null,
      });
      featureIndex++;
    }
  }

  if (tracks.length === 0) {
    const trackCount = doc.getElementsByTagName('trk').length;
    if (trackCount === 0) {
      throw new GpxParseError('No tracks found in GPX file');
    }
    throw new GpxParseError('Track has insufficient points (need at least 2)');
  }

  return { name: filename, raw: buffer, tracks };
}

export async function parseGpxFile(file: File): Promise<GpxFile> {
  const buffer = await file.arrayBuffer();
  return parseGpxBuffer(buffer, file.name);
}
