# Contract: Optional Server Export API

**Version**: 1.0 | **Date**: 2026-06-04

Base URL from `VITE_EXPORT_API_URL` (e.g. `http://localhost:3001`). All endpoints JSON unless
noted. GPX is **only** transmitted on this path after client consent (FR-023).

## POST /export/jobs

Creates a 4K render job from manifest + GPX.

**Request**: `multipart/form-data`

| Part | Content-Type | Required | Description |
|------|----------------|----------|-------------|
| `manifest` | application/json | yes | `AnimationManifest` (see [data-model.md](../data-model.md)) |
| `gpx` | application/gpx+xml | yes | Original GPX file bytes |

**Response** `201`:

```json
{
  "jobId": "uuid",
  "status": "queued"
}
```

**Errors**: `400` validation, `413` file too large, `503` renderer unavailable

## GET /export/jobs/:jobId

**Response** `200`:

```json
{
  "jobId": "uuid",
  "status": "queued | running | done | error",
  "progress": 0,
  "downloadUrl": "https://.../file.mp4 | null",
  "error": "string | null"
}
```

## GET /export/jobs/:jobId/download

Returns `video/mp4` when `status === done`. `404` if not ready.

## Limits (v1)

| Limit | Value |
|-------|-------|
| Max GPX size | 50 MB |
| Max job duration | 15 min wall-clock |
| Concurrent jobs per IP | 1 |

## Client consent payload (UI contract)

Before `POST`, UI shows:

- GPX filename and size
- Manifest summary (resolution, duration estimate, style)
- Checkbox: "Upload GPX to server for rendering"

Export button disabled until checked (server path only).
