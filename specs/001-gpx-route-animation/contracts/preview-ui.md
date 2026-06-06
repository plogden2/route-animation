# Contract: Preview Page UI

**Version**: 1.0 | **Date**: 2026-06-04

`index.html` hosts a single-page preview. Public API is DOM + keyboard (no external REST).

## Regions

| Region | ID (suggested) | Purpose |
|--------|----------------|---------|
| Map | `#map` | Full-bleed Mapbox container |
| File | `#file-input` | GPX file picker + drop zone |
| Track | `#track-select` | `<select>` visible iff `tracks.length > 1` |
| Transport | `#transport` | Play, Pause, Restart, Loop toggle |
| Speed | `#speed-slider` | 0.25×–4× (labels TBD) |
| Colors | `#color-ridden`, `#color-unridden` | `<input type="color">` |
| Head | `#head-toggle` | Checkbox |
| Start | `#start-slider` | 0–100; syncs with map pick |
| Export | `#export-panel` | Client/server choice, progress, download link |

## Keyboard

| Key | Action |
|-----|--------|
| `Space` | Toggle play/pause |
| `R` | Restart |
| `L` | Toggle loop |

Focus must not be trapped in map for transport to work (map `keyboard: false` or focus trap on controls).

## Events (internal)

| Event | Payload | When |
|-------|---------|------|
| `gpx:loaded` | `{ tracks }` | Parse complete |
| `track:selected` | `{ trackId }` | User picks track |
| `playback:phase` | `{ phase }` | Phase transition |
| `export:progress` | `{ percent, path }` | Export tick |

## Reduced motion

When `(prefers-reduced-motion: reduce)`:

- Do not auto-start play on load
- Skip `intro_*`, `follow`, `outro` camera automation
- Show full route with `fitBounds`
- Export panel shows note: "Video will use static or minimal motion"
