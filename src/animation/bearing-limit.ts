/** Clamp bearing (0–360) to an allowed arc. When min < max, uses inclusive [min, max]. */
export function clampBearingToArc(bearing: number, minDeg: number, maxDeg: number): number {
  const b = ((bearing % 360) + 360) % 360;
  const min = ((minDeg % 360) + 360) % 360;
  const max = ((maxDeg % 360) + 360) % 360;

  /** min === max locks bearing (0° = north up). */
  if (min === max) return min;

  if (min < max) {
    if (b < min) return min;
    if (b > max) return max;
    return b;
  }

  // Wrap-around arc (e.g. 270°–90°): allowed outside (min, max)
  if (b >= min || b <= max) return b;
  const toMin = Math.min((b - min + 360) % 360, (min - b + 360) % 360);
  const toMax = Math.min((b - max + 360) % 360, (max - b + 360) % 360);
  return toMin <= toMax ? min : max;
}
