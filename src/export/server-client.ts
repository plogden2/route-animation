import type { AnimationManifest } from '../types';

export interface ExportJobStatus {
  jobId: string;
  status: 'queued' | 'running' | 'done' | 'error';
  progress: number;
  downloadUrl: string | null;
  error: string | null;
}

export async function createServerExportJob(
  apiBase: string,
  manifest: AnimationManifest,
  gpxFile: File,
): Promise<{ jobId: string }> {
  const form = new FormData();
  form.append('manifest', new Blob([JSON.stringify(manifest)], { type: 'application/json' }));
  form.append('gpx', gpxFile);

  const res = await fetch(`${apiBase.replace(/\/$/, '')}/export/jobs`, {
    method: 'POST',
    body: form,
  });

  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Export failed (${res.status})`);
  }

  return res.json() as Promise<{ jobId: string }>;
}

export async function pollExportJob(
  apiBase: string,
  jobId: string,
  onProgress: (status: ExportJobStatus) => void,
  intervalMs = 1500,
): Promise<ExportJobStatus> {
  const base = apiBase.replace(/\/$/, '');
  for (;;) {
    const res = await fetch(`${base}/export/jobs/${jobId}`);
    if (!res.ok) throw new Error(`Poll failed (${res.status})`);
    const status = (await res.json()) as ExportJobStatus;
    onProgress(status);
    if (status.status === 'done' || status.status === 'error') return status;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}
