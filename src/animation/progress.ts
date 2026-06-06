import type { Route, RouteSegment } from '../types';

export function coordinateAtDistance(route: Route, distanceM: number): [number, number] {
  const clamped = Math.max(0, Math.min(distanceM, route.totalMeters));
  const cum = route.cumulativeMeters;
  const coords = route.coordinates;
  if (cum.length === 0 || coords.length === 0) {
    return coords[0] ?? [0, 0];
  }
  if (clamped <= 0) return coords[0];
  if (clamped >= route.totalMeters) return coords[coords.length - 1];

  let lo = 0;
  let hi = cum.length - 1;
  while (lo < hi - 1) {
    const mid = (lo + hi) >> 1;
    if (cum[mid] <= clamped) lo = mid;
    else hi = mid;
  }
  const span = cum[hi] - cum[lo];
  const t = span > 0 ? (clamped - cum[lo]) / span : 0;
  return [
    coords[lo][0] + t * (coords[hi][0] - coords[lo][0]),
    coords[lo][1] + t * (coords[hi][1] - coords[lo][1]),
  ];
}

/** Map wall-clock elapsed (seconds) along follow phase to distance using GPX segments or uniform fallback. */
export function distanceAfterElapsed(
  route: Route,
  startM: number,
  elapsedS: number,
  mainDurationS: number,
): number {
  const spanM = route.totalMeters - startM;
  if (spanM <= 0) return route.totalMeters;

  const segments = filterSegments(route.segments, startM, route.totalMeters);
  const totalWeight = segments.reduce((s, seg) => s + seg.durationS, 0);

  if (totalWeight <= 0 || segments.length === 0) {
    const t = Math.min(1, elapsedS / mainDurationS);
    return startM + t * spanM;
  }

  const targetWeight = (elapsedS / mainDurationS) * totalWeight;
  let consumed = 0;
  for (const seg of segments) {
    if (consumed + seg.durationS >= targetWeight) {
      const frac = (targetWeight - consumed) / seg.durationS;
      return seg.startM + frac * (seg.endM - seg.startM);
    }
    consumed += seg.durationS;
  }
  return route.totalMeters;
}

function filterSegments(
  segments: RouteSegment[],
  startM: number,
  endM: number,
): RouteSegment[] {
  const result: RouteSegment[] = [];
  for (const seg of segments) {
    if (seg.endM <= startM || seg.startM >= endM) continue;
    const s = Math.max(seg.startM, startM);
    const e = Math.min(seg.endM, endM);
    const len = seg.endM - seg.startM;
    const frac = len > 0 ? (e - s) / len : 1;
    result.push({
      startM: s,
      endM: e,
      durationS: seg.durationS * frac,
    });
  }
  return result;
}

export function percentFromDistance(distanceM: number, totalM: number): number {
  if (totalM <= 0) return 0;
  return (distanceM / totalM) * 100;
}

export function distanceFromPercent(percent: number, totalM: number): number {
  return (percent / 100) * totalM;
}
