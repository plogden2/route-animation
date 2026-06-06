export interface FrameSample {
  timeS: number;
  label: string;
  luminance: number;
  dark: boolean;
  fingerprint: string;
}

export interface ExportVerificationResult {
  ok: boolean;
  durationS: number;
  samples: FrameSample[];
  errors: string[];
}

const DARK_LUMINANCE = 18;
const STATIC_LUMINANCE_EPS = 2;

function sampleLuminance(imageData: ImageData): number {
  const { data, width, height } = imageData;
  let sum = 0;
  const pixels = width * height;
  for (let i = 0; i < data.length; i += 4) {
    sum += data[i]! * 0.299 + data[i + 1]! * 0.587 + data[i + 2]! * 0.114;
  }
  return sum / pixels;
}

/** Compact fingerprint to detect duplicate frames across the video. */
function frameFingerprint(imageData: ImageData): string {
  const { data, width, height } = imageData;
  let hash = 0;
  const step = Math.max(4, Math.floor((width * height) / 512));
  for (let p = 0; p < width * height; p += step) {
    const i = p * 4;
    hash = (hash * 31 + data[i]! + data[i + 1]! + data[i + 2]!) | 0;
  }
  return `${width}x${height}:${hash}`;
}

function seekVideo(video: HTMLVideoElement, timeS: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const onSeeked = () => {
      video.removeEventListener('seeked', onSeeked);
      video.removeEventListener('error', onError);
      resolve();
    };
    const onError = () => {
      video.removeEventListener('seeked', onSeeked);
      video.removeEventListener('error', onError);
      reject(new Error('Video seek failed'));
    };
    video.addEventListener('seeked', onSeeked);
    video.addEventListener('error', onError);
    video.currentTime = Math.max(0, Math.min(timeS, Math.max(0, video.duration - 0.05)));
  });
}

export async function verifyExportBlob(blob: Blob): Promise<ExportVerificationResult> {
  const url = URL.createObjectURL(blob);
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.src = url;

  await new Promise<void>((resolve, reject) => {
    video.onloadedmetadata = () => resolve();
    video.onerror = () => reject(new Error('Could not load exported video'));
  });

  const durationS = video.duration;
  if (!Number.isFinite(durationS) || durationS <= 0) {
    URL.revokeObjectURL(url);
    return {
      ok: false,
      durationS: 0,
      samples: [],
      errors: ['Exported video has invalid duration'],
    };
  }

  const checkpoints: Array<{ label: string; timeS: number }> = [
    { label: 'intro-start', timeS: 0.25 },
    { label: 'intro-mid', timeS: durationS * 0.08 },
    { label: 'follow-start', timeS: durationS * 0.24 },
    { label: 'follow-mid', timeS: durationS * 0.5 },
    { label: 'outro-mid', timeS: durationS * 0.86 },
    { label: 'hold-end', timeS: durationS - 0.25 },
  ];

  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    URL.revokeObjectURL(url);
    return {
      ok: false,
      durationS,
      samples: [],
      errors: ['Could not create verification canvas'],
    };
  }

  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const samples: FrameSample[] = [];
  const errors: string[] = [];

  for (const { label, timeS } of checkpoints) {
    await seekVideo(video, timeS);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const luminance = sampleLuminance(imageData);
    const fingerprint = frameFingerprint(imageData);
    const dark = luminance < DARK_LUMINANCE;
    samples.push({ timeS, label, luminance, dark, fingerprint });
    if (dark) {
      errors.push(`${label} at ${timeS.toFixed(2)}s is too dark (luminance ${luminance.toFixed(1)})`);
    }
  }

  const uniqueFingerprints = new Set(samples.map((s) => s.fingerprint));
  if (uniqueFingerprints.size < 3) {
    errors.push(
      `Video appears static (${uniqueFingerprints.size} unique frame fingerprint(s) across ${samples.length} checkpoints)`,
    );
  }

  const lumSpread =
    Math.max(...samples.map((s) => s.luminance)) - Math.min(...samples.map((s) => s.luminance));
  if (lumSpread < STATIC_LUMINANCE_EPS) {
    errors.push(
      `Video luminance never changes (spread ${lumSpread.toFixed(2)}); camera animation may be missing`,
    );
  }

  const intro = samples.find((s) => s.label === 'intro-start');
  const outro = samples.find((s) => s.label === 'outro-mid');
  if (intro && outro && intro.fingerprint === outro.fingerprint) {
    errors.push('Intro and outro frames are identical; zoom in/out is not visible in export');
  }

  URL.revokeObjectURL(url);
  return { ok: errors.length === 0, durationS, samples, errors };
}
