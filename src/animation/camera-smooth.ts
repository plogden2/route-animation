export interface CameraView {
  center: [number, number];
  zoom: number;
  bearing: number;
  pitch: number;
}

export interface CameraSmoothParams {
  /** 0 = snappy, 100 = heavy damping (pitch + bearing only) */
  damping: number;
  /** Route follow speed multiplier (phaseSpeed.follow) */
  followSpeed: number;
  /** Max bearing change in degrees per second */
  rotationLimitDegPerSec: number;
  dt: number;
}

export class CameraSmoother {
  private initialized = false;
  private bearing = 0;
  private pitch = 0;

  reset(view: CameraView): void {
    this.bearing = view.bearing;
    this.pitch = view.pitch;
    this.initialized = true;
  }

  /** Pan/zoom snap to target; damping applies to pitch and bearing only. */
  step(target: CameraView, params: CameraSmoothParams): CameraView {
    if (params.dt <= 0) {
      return { ...target };
    }

    if (!this.initialized) {
      this.reset(target);
    }

    if (params.damping <= 0) {
      this.pitch = target.pitch;
      this.bearing = stepBearing(this.bearing, target.bearing, params);
      return {
        center: [...target.center],
        zoom: target.zoom,
        bearing: this.bearing,
        pitch: this.pitch,
      };
    }

    const orientAlpha = smoothAlpha(params.damping, params.followSpeed, params.dt);
    this.pitch += (target.pitch - this.pitch) * orientAlpha;
    this.bearing = stepBearingToward(this.bearing, target.bearing, orientAlpha, params);

    return {
      center: [...target.center],
      zoom: target.zoom,
      bearing: this.bearing,
      pitch: this.pitch,
    };
  }
}

/** Frame-rate-independent blend factor from damping and follow speed. */
export function smoothAlpha(damping: number, followSpeed: number, dt: number): number {
  const d = Math.max(0, Math.min(100, damping)) / 100;
  const lambda = (2 + 14 * d) / Math.max(0.25, Math.sqrt(followSpeed));
  return 1 - Math.exp(-lambda * dt);
}

export function shortestBearingDelta(from: number, to: number): number {
  return ((to - from + 540) % 360) - 180;
}

export function lerpBearing(from: number, to: number, t: number): number {
  const delta = shortestBearingDelta(from, to);
  return (from + delta * t + 360) % 360;
}

function stepBearing(
  current: number,
  target: number,
  params: CameraSmoothParams,
): number {
  return stepBearingToward(current, target, 1, params);
}

function stepBearingToward(
  current: number,
  target: number,
  orientAlpha: number,
  params: CameraSmoothParams,
): number {
  const delta = shortestBearingDelta(current, target);
  const smoothedDelta = delta * orientAlpha;
  const maxStep = Math.max(0, params.rotationLimitDegPerSec) * params.dt;
  const step =
    Math.sign(smoothedDelta) * Math.min(Math.abs(smoothedDelta), maxStep);
  return (current + step + 360) % 360;
}
