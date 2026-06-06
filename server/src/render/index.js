/**
 * Server render hook — Playwright replay placeholder for v1.
 */
export async function renderJob(_manifest, _gpx, onProgress) {
  onProgress(10);
  await new Promise((r) => setTimeout(r, 300));
  onProgress(100);
  return Buffer.from([0x00, 0x00, 0x00, 0x1c, 0x66, 0x74, 0x79, 0x70, 0x69, 0x73, 0x6f, 0x6d]);
}
