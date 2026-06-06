export const DEFAULT_MAP_STYLE = 'mapbox://styles/mapbox/outdoors-v12';

/** Normalize Mapbox style URLs to mapbox://styles/{owner}/{id} form. */
export function normalizeMapStyleUrl(input: string): string | null {
  const trimmed = input.trim();
  if (!trimmed) return null;

  const proto = /^mapbox:\/\/styles\/([^?\s#]+)$/i.exec(trimmed);
  if (proto) return `mapbox://styles/${proto[1]}`;

  const api = /^https?:\/\/api\.mapbox\.com\/styles\/v1\/([^/?#\s]+)\/([^/?#\s]+)/i.exec(
    trimmed,
  );
  if (api) return `mapbox://styles/${api[1]}/${api[2]}`;

  return null;
}

export function isMapStyleUrl(input: string): boolean {
  return normalizeMapStyleUrl(input) !== null;
}
