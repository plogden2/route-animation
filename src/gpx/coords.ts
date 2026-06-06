import type { Position } from 'geojson';
import { MAX_VERTICES } from '../config';

/** Evenly sample coordinates (always keeps first and last). */
export function downsampleCoords(
  coords: [number, number][],
  maxPoints: number,
): { coords: [number, number][]; sourceIndices: number[] } {
  if (coords.length <= maxPoints) {
    const indices = new Array<number>(coords.length);
    for (let i = 0; i < coords.length; i++) indices[i] = i;
    return { coords, sourceIndices: indices };
  }
  const out: [number, number][] = [];
  const indices: number[] = [];
  const step = (coords.length - 1) / (maxPoints - 1);
  for (let i = 0; i < maxPoints; i++) {
    const idx = Math.min(coords.length - 1, Math.round(i * step));
    if (indices.length > 0 && indices[indices.length - 1] === idx) continue;
    indices.push(idx);
    out.push(coords[idx]);
  }
  const lastIdx = coords.length - 1;
  if (indices[indices.length - 1] !== lastIdx) {
    indices.push(lastIdx);
    out.push(coords[lastIdx]);
  }
  return { coords: out, sourceIndices: indices };
}

/** Downsample GeoJSON positions without building a full copy of huge tracks first. */
export function coordsFromPositions(
  positions: Position[],
  maxPoints = MAX_VERTICES,
): { coordinates: [number, number][]; pointCount: number; sourceIndices: number[] } {
  const pointCount = positions.length;
  if (pointCount < 2) {
    return { coordinates: [], pointCount, sourceIndices: [] };
  }
  if (pointCount <= maxPoints) {
    const coordinates = new Array<[number, number]>(pointCount);
    for (let i = 0; i < pointCount; i++) {
      coordinates[i] = [positions[i][0], positions[i][1]];
    }
    const sourceIndices = new Array<number>(pointCount);
    for (let i = 0; i < pointCount; i++) sourceIndices[i] = i;
    return { coordinates, pointCount, sourceIndices };
  }
  const out: [number, number][] = [];
  const sourceIndices: number[] = [];
  const step = (pointCount - 1) / (maxPoints - 1);
  for (let i = 0; i < maxPoints; i++) {
    const idx = Math.min(pointCount - 1, Math.round(i * step));
    if (sourceIndices.length > 0 && sourceIndices[sourceIndices.length - 1] === idx) continue;
    sourceIndices.push(idx);
    const p = positions[idx];
    out.push([p[0], p[1]]);
  }
  const lastIdx = pointCount - 1;
  if (sourceIndices[sourceIndices.length - 1] !== lastIdx) {
    sourceIndices.push(lastIdx);
    const p = positions[lastIdx];
    out.push([p[0], p[1]]);
  }
  return { coordinates: out, pointCount, sourceIndices };
}

export function haversineM(a: [number, number], b: [number, number]): number {
  const R = 6371000;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b[1] - a[1]);
  const dLon = toRad(b[0] - a[0]);
  const lat1 = toRad(a[1]);
  const lat2 = toRad(b[1]);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}
