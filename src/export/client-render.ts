import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { EXPORT_FPS, EXPORT_RESOLUTION } from '../config';
import type { AnimationManifest } from '../types';

export type FrameRenderer = (frameIndex: number, totalFrames: number) => Promise<void>;

export type ExportProgressCallback = (percent: number, status?: string) => void;

export type CaptureRetryCallback = () => Promise<void>;

const ENCODER_CANDIDATES = [
  'avc1.640033',
  'avc1.4d4033',
  'avc1.42E01E',
] as const;

async function resolveEncoderConfig(
  width: number,
  height: number,
  fps: number,
): Promise<VideoEncoderConfig> {
  for (const codec of ENCODER_CANDIDATES) {
    const config: VideoEncoderConfig = {
      codec,
      width,
      height,
      bitrate: 20_000_000,
      framerate: fps,
    };
    const { supported } = await VideoEncoder.isConfigSupported(config);
    if (supported) return config;
  }
  throw new Error(
    `No supported H.264 encoder for ${width}×${height} in this browser. Try Chrome or Edge.`,
  );
}

function scaledVideoFrame(
  bitmap: ImageBitmap,
  width: number,
  height: number,
  timestampUs: number,
  durationUs: number,
): VideoFrame {
  const surface = new OffscreenCanvas(width, height);
  const ctx = surface.getContext('2d');
  if (!ctx) {
    bitmap.close();
    throw new Error('Could not create export canvas');
  }
  ctx.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();
  return new VideoFrame(surface, { timestamp: timestampUs, duration: durationUs });
}

function isCanvasMostlyDark(canvas: HTMLCanvasElement): boolean {
  const surface = new OffscreenCanvas(
    Math.min(320, canvas.width),
    Math.min(180, canvas.height),
  );
  const ctx = surface.getContext('2d');
  if (!ctx) return false;
  ctx.drawImage(canvas, 0, 0, surface.width, surface.height);
  const { data } = ctx.getImageData(0, 0, surface.width, surface.height);
  let sum = 0;
  for (let i = 0; i < data.length; i += 4) {
    sum += data[i]! * 0.299 + data[i + 1]! * 0.587 + data[i + 2]! * 0.114;
  }
  return sum / (data.length / 4) < 18;
}

async function captureMapCanvasBitmap(onRetry?: CaptureRetryCallback): Promise<ImageBitmap | null> {
  const canvas = document.querySelector('#map canvas') as HTMLCanvasElement | null;
  if (!canvas) return null;

  for (let attempt = 0; attempt < 5; attempt++) {
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    });
    const bitmap = await createImageBitmap(canvas);
    if (!isCanvasMostlyDark(canvas) || attempt === 4) return bitmap;
    bitmap.close();
    await onRetry?.();
    await new Promise<void>((resolve) => window.setTimeout(resolve, 150 * (attempt + 1)));
  }
  return null;
}

export async function encodeFramesToMp4(
  captureFrame: () => Promise<ImageBitmap | null>,
  totalFrames: number,
  fps: number,
  onProgress: (percent: number) => void,
): Promise<Blob> {
  const { width, height } = EXPORT_RESOLUTION;
  const muxer = new Muxer({
    target: new ArrayBufferTarget(),
    video: { codec: 'avc', width, height },
    fastStart: 'in-memory',
  });

  if (typeof VideoEncoder === 'undefined') {
    throw new Error('WebCodecs not available in this browser. Try Chrome or Edge.');
  }

  const encoderConfig = await resolveEncoderConfig(width, height, fps);
  const frameDurationUs = Math.round(1_000_000 / fps);

  let encoderError: Error | null = null;
  const encoder = new VideoEncoder({
    output: (chunk, meta) => muxer.addVideoChunk(chunk, meta),
    error: (e) => {
      encoderError = e instanceof Error ? e : new Error(String(e));
    },
  });

  encoder.configure(encoderConfig);

  let encodedIndex = 0;
  for (let i = 0; i < totalFrames; i++) {
    if (encoderError) throw encoderError;
    if (encoder.state === 'closed') {
      throw encoderError ?? new Error('Video encoder closed unexpectedly');
    }

    const bitmap = await captureFrame();
    if (!bitmap) {
      throw new Error(`Failed to capture frame ${i + 1} of ${totalFrames}`);
    }

    const videoFrame = scaledVideoFrame(
      bitmap,
      width,
      height,
      encodedIndex * frameDurationUs,
      frameDurationUs,
    );

    try {
      encoder.encode(videoFrame, { keyFrame: encodedIndex % fps === 0 });
    } finally {
      videoFrame.close();
    }

    encodedIndex++;
    onProgress(Math.round((encodedIndex / totalFrames) * 100));
  }

  if (encoder.state === 'closed') {
    throw encoderError ?? new Error('Video encoder closed before flush');
  }

  await encoder.flush();
  encoder.close();
  muxer.finalize();
  const buffer = (muxer.target as ArrayBufferTarget).buffer;
  return new Blob([buffer], { type: 'video/mp4' });
}

export function estimateFrameCount(manifest: AnimationManifest): number {
  const { introS, mainS, outroS, holdS } = manifest.camera;
  const durationS = introS + mainS + outroS + holdS;
  return Math.ceil(durationS * manifest.fps);
}

export async function renderClientExport(
  manifest: AnimationManifest,
  captureFrame: FrameRenderer,
  onProgress: ExportProgressCallback,
  onCaptureRetry?: CaptureRetryCallback,
): Promise<Blob> {
  const total = estimateFrameCount(manifest);
  let frame = 0;

  onProgress(0, `Rendering frame 0 of ${total}…`);

  const capture = async () => {
    const i = frame;
    frame++;
    onProgress(
      Math.round((i / total) * 88),
      `Rendering frame ${i + 1} of ${total}…`,
    );
    await captureFrame(i, total);
    onProgress(
      Math.round(((i + 1) / total) * 88),
      `Rendering frame ${i + 1} of ${total}…`,
    );
    return captureMapCanvasBitmap(onCaptureRetry);
  };

  return encodeFramesToMp4(capture, total, manifest.fps, (encodePercent) => {
    onProgress(
      88 + Math.round(encodePercent * 0.12),
      encodePercent < 100 ? 'Encoding video…' : 'Finalizing…',
    );
  });
}
