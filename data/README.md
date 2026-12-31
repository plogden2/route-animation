# data/

Local data that is not scratch and is too large for git (`tmp/` is scratch). Only this README is tracked.

Small shared files (the route by day, map frame, state/province borders, map labels, and ambient riding-sound loop) are committed in `route_animation/assets/`.

| Folder | What it holds | Read by | How it is rebuilt |
| --- | --- | --- | --- |
| `riders/<race>/` | Saved Trackleaders race histories: `replay.js`, `route.js`, `full/<Rider>.js` | `python -m route_animation.riders build --race <race> ...` | `python -m route_animation.riders fetch <race> --only "Grand Depart" Southbound` (network) |
| `tiles/` | OpenTopoMap tiles, `<zoom>_<x>_<y>.png`, cached once across all renders | `route_card.basemap` (`day_map`, `end_card`, `detour_map`, `route_data build`) | Fetched automatically when missing unless `--offline`. Override with `ROUTE_ANIMATION_TILES` or `--tiles` |
| `route/basemap.png` | Whole-route map picture (3840x2160) behind `day_map` and the `end_card` minimap | `day_map`, `end_card` | `python -m route_animation.route_data build --rides <folder> --fetch` |
| `ne/` | Natural Earth 1:50m Admin 1 states & provinces GeoJSON (public domain) | `route_data build` (generates `route_animation/assets/route/borders.json`) | Download from naturalearthdata.com (`ne_50m_admin_1_states_provinces.geojson`) |

Committed in `route_animation/assets/`:

- `route/days.json`: whole route by day (~600 `[lon, lat]` points per ride file)
- `route/days_table.json`: per ride file figures, clock times, covered days, and overnight stops
- `route/box.json`: whole-route bounding box (`west`, `east`, `south`, `north`)
- `route/borders.json`: state and province borders crossed by the route (Natural Earth 1:50m)
- `route/labels.json`: region, endpoint, and town labels for maps
- `sound/riding_bed.ogg`: 30-second looping ambient riding-sound bed for rendered clips
