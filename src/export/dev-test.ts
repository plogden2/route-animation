import { buildAnimationManifest } from './manifest';
import { renderClientExport } from './client-render';
import { verifyExportBlob } from './verify-frames';
import type { ExportPanelContext } from '../ui/export-panel';

/** Faster settings for automated export verification (dev/CI only). */
const VERIFY_MANIFEST_OVERRIDES = {
  fps: 10,
  resolution: { width: 1280, height: 720 },
  phaseSpeed: { intro: 4, follow: 4, outro: 4 },
} as const;

export interface RouteAnimationTestApi {
  isRouteReady: () => boolean;
  runExportVerification: () => Promise<Awaited<ReturnType<typeof verifyExportBlob>>>;
}

export function installDevExportTest(ctx: ExportPanelContext): void {
  const api: RouteAnimationTestApi = {
    isRouteReady: () => ctx.getRoute() !== null,
    runExportVerification: async () => {
      const route = ctx.getRoute();
      if (!route) {
        return {
          ok: false,
          durationS: 0,
          samples: [],
          errors: ['No route loaded'],
        };
      }

      await ctx.onExportBegin?.();

      const manifest = buildAnimationManifest(
        ctx.appearance,
        route,
        VERIFY_MANIFEST_OVERRIDES.phaseSpeed,
        ctx.getMapStyleUrl(),
      );
      manifest.fps = VERIFY_MANIFEST_OVERRIDES.fps;
      manifest.resolution = { ...VERIFY_MANIFEST_OVERRIDES.resolution };

      const savedPhaseSpeed = { ...ctx.playback.phaseSpeed };
      Object.assign(ctx.playback.phaseSpeed, VERIFY_MANIFEST_OVERRIDES.phaseSpeed);
      ctx.setExportRenderFps?.(manifest.fps);
      try {
        const blob = await renderClientExport(manifest, ctx.renderFrame, () => {}, ctx.onCaptureRetry);
        return verifyExportBlob(blob);
      } finally {
        Object.assign(ctx.playback.phaseSpeed, savedPhaseSpeed);
      }
    },
  };

  (window as unknown as { __routeAnimationTest: RouteAnimationTestApi }).__routeAnimationTest =
    api;
}
