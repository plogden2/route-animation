#!/usr/bin/env node
/**
 * End-to-end export verification against a running dev server.
 * Usage: node scripts/verify-export.mjs [gpx-path] [base-url]
 */
import { chromium } from 'playwright';
import { existsSync } from 'node:fs';

const gpxPath =
  process.argv[2] ?? 'C:\\Users\\gener\\Downloads\\Tuscobia_Win.gpx';
const baseUrl = process.argv[3] ?? 'http://localhost:5174';

if (!existsSync(gpxPath)) {
  console.error(`GPX not found: ${gpxPath}`);
  process.exit(1);
}

console.log(`GPX: ${gpxPath}`);
console.log(`App: ${baseUrl}`);

async function launchBrowser() {
  try {
    return await chromium.launch({
      headless: true,
      channel: 'chrome',
      args: ['--enable-webgl', '--ignore-gpu-blocklist', '--use-gl=angle'],
    });
  } catch {
    return chromium.launch({
      headless: true,
      args: ['--enable-webgl', '--ignore-gpu-blocklist', '--use-gl=angle'],
    });
  }
}

const browser = await launchBrowser();
const page = await browser.newPage();
page.setDefaultTimeout(900_000);

try {
  await page.goto(baseUrl, { waitUntil: 'networkidle' });
  await page.setInputFiles('#file-input', gpxPath);

  console.log('Waiting for route…');
  await page.waitForFunction(
    () => window.__routeAnimationTest?.isRouteReady?.() === true,
    undefined,
    { timeout: 180_000 },
  );
  console.log('Route loaded. Running export verification…');

  const result = await page.evaluate(async () => {
    const api = window.__routeAnimationTest;
    if (!api) throw new Error('Dev export test API not available');
    return api.runExportVerification();
  });

  console.log('\nExport verification result:');
  console.log(`  Duration: ${result.durationS.toFixed(2)}s`);
  for (const sample of result.samples) {
    console.log(
      `  ${sample.label.padEnd(14)} t=${sample.timeS.toFixed(2)}s  luminance=${sample.luminance.toFixed(1)}  fp=${sample.fingerprint}  ${sample.dark ? 'DARK' : 'ok'}`,
    );
  }

  if (result.errors.length) {
    console.error('\nErrors:');
    for (const err of result.errors) console.error(`  - ${err}`);
    process.exit(1);
  }

  console.log('\nExport verification passed.');
} catch (e) {
  console.error('\nVerification failed:', e instanceof Error ? e.message : e);
  process.exit(1);
} finally {
  await browser.close();
}
