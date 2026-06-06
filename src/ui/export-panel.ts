import { getExportApiUrl, EXPORT_FPS } from '../config';
import { buildAnimationManifest } from '../export/manifest';
import { renderClientExport } from '../export/client-render';
import { createServerExportJob, pollExportJob } from '../export/server-client';
import type { AppearanceSettings, GpxFile, PlaybackState, Route } from '../types';

export interface ExportPanelContext {
  getRoute: () => Route | null;
  getGpx: () => GpxFile | null;
  appearance: AppearanceSettings;
  playback: PlaybackState;
  getMapStyleUrl: () => string;
  renderFrame: (frameIndex: number, totalFrames: number) => Promise<void>;
  onExportBegin?: () => void | Promise<void>;
  setExportRenderFps?: (fps: number) => void;
  onCaptureRetry?: () => Promise<void>;
}

let exportRunning = false;

export function wireExportPanel(
  ctx: ExportPanelContext,
  els: {
    panel: HTMLElement;
    note: HTMLElement;
    consentLabel: HTMLLabelElement;
    consent: HTMLInputElement;
    btnClient: HTMLButtonElement;
    btnServer: HTMLButtonElement;
    progress: HTMLProgressElement;
    download: HTMLAnchorElement;
  },
): void {
  const apiUrl = getExportApiUrl();
  if (apiUrl) {
    els.btnServer.hidden = false;
    els.consentLabel.hidden = false;
  }

  els.btnClient.addEventListener('click', () => runClientExport(ctx, els));
  els.btnServer.addEventListener('click', () => runServerExport(ctx, els, apiUrl!));
}

async function runClientExport(
  ctx: ExportPanelContext,
  els: {
    progress: HTMLProgressElement;
    download: HTMLAnchorElement;
    note: HTMLElement;
  },
): Promise<void> {
  if (exportRunning) {
    els.note.textContent = 'Export already in progress';
    return;
  }
  const route = ctx.getRoute();
  if (!route) {
    els.note.textContent = 'Load a route first';
    return;
  }

  exportRunning = true;
  els.progress.hidden = false;
  els.progress.max = 100;
  els.progress.value = 0;
  els.note.textContent = 'Preparing export…';

  try {
    await ctx.onExportBegin?.();
  } catch (e) {
    exportRunning = false;
    els.note.textContent = e instanceof Error ? e.message : 'Export preparation failed';
    return;
  }

  const manifest = buildAnimationManifest(
    ctx.appearance,
    route,
    ctx.playback.phaseSpeed,
    ctx.getMapStyleUrl(),
  );
  ctx.setExportRenderFps?.(manifest.fps);

  try {
    const blob = await renderClientExport(
      manifest,
      ctx.renderFrame,
      (percent, status) => {
        els.progress.value = Math.min(100, Math.max(0, percent));
        if (status) els.note.textContent = status;
      },
      ctx.onCaptureRetry,
    );
    els.progress.value = 100;
    const url = URL.createObjectURL(blob);
    els.download.href = url;
    els.download.hidden = false;
    els.note.textContent = 'Export complete';
  } catch (e) {
    els.note.textContent = e instanceof Error ? e.message : 'Export failed';
  } finally {
    ctx.setExportRenderFps?.(EXPORT_FPS);
    exportRunning = false;
  }
}

async function runServerExport(
  ctx: ExportPanelContext,
  els: {
    consent: HTMLInputElement;
    progress: HTMLProgressElement;
    download: HTMLAnchorElement;
    note: HTMLElement;
  },
  apiUrl: string,
): Promise<void> {
  if (!els.consent.checked) {
    els.note.textContent = 'Confirm GPX upload to continue';
    return;
  }
  const route = ctx.getRoute();
  const gpx = ctx.getGpx();
  if (!route || !gpx) return;

  exportRunning = true;
  els.progress.hidden = false;
  els.progress.max = 100;
  els.progress.value = 0;

  try {
    const manifest = buildAnimationManifest(
      ctx.appearance,
      route,
      ctx.playback.phaseSpeed,
      ctx.getMapStyleUrl(),
    );
    const file = new File([gpx.raw], gpx.name, { type: 'application/gpx+xml' });
    const { jobId } = await createServerExportJob(apiUrl, manifest, file);
    const status = await pollExportJob(apiUrl, jobId, (s) => {
      els.progress.value = Math.min(100, Math.max(0, s.progress));
      els.note.textContent = `Server: ${s.status}`;
    });
    if (status.status === 'done' && status.downloadUrl) {
      els.download.href = status.downloadUrl;
      els.download.hidden = false;
    } else if (status.error) {
      els.note.textContent = status.error;
    }
  } catch (e) {
    els.note.textContent = e instanceof Error ? e.message : 'Server export failed';
  } finally {
    exportRunning = false;
  }
}

export function isExportRunning(): boolean {
  return exportRunning;
}
