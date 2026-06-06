import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { GpxParseError, parseGpxBuffer } from '../../src/gpx/parse';

const fixtureDir = join(dirname(fileURLToPath(import.meta.url)), '../fixtures');

describe('parseGpxBuffer', () => {
  it('parses sample GPX with one track', () => {
    const buf = readFileSync(join(fixtureDir, 'sample.gpx'));
    const file = parseGpxBuffer(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), 'sample.gpx');
    expect(file.tracks.length).toBeGreaterThanOrEqual(1);
    expect(file.tracks[0].pointCount).toBeGreaterThanOrEqual(2);
  });

  it('rejects empty buffer', () => {
    expect(() => parseGpxBuffer(new ArrayBuffer(0), 'empty.gpx')).toThrow(GpxParseError);
  });

  it('rejects invalid XML', () => {
    const buf = new TextEncoder().encode('<not-gpx></not-gpx>').buffer;
    expect(() => parseGpxBuffer(buf, 'bad.gpx')).toThrow(GpxParseError);
  });
});
