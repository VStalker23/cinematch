# Media and playback

CineMatch plays media with the browser's HTML5 `<video>` element. Only use videos you own, are licensed to
use, or that are verified public domain. Record the attribution in the movie's **content rights / source**
field. Uploads require rights information. MovieLens does not include any video.

## Local files

The normal workflow is to create a movie and upload its media via **Admin**. For manually managed
files, put them under `backend/media/` (override with `MEDIA_ROOT`). Contents are git-ignored.

```powershell
New-Item -ItemType Directory backend\media\films -Force
Copy-Item C:\path\to\your-authorized-video.mp4 backend\media\films\my-film.mp4
Copy-Item C:\path\to\captions.vtt backend\media\films\my-film.vtt   # optional
```

A local movie shows "Available to watch" only when its referenced video exists.
Otherwise the UI says it is unavailable and no Watch button is shown. In the admin page you can set `video_ref`,
`subtitle_ref`, `duration_seconds`, and `rights_source` (use the real duration so resume/completion are accurate).
Existing `media/demo` paths remain valid; do not remove or rename that directory without checking its contents.

Serving: Starlette `FileResponse` (HTTP `Range` → `206 Partial Content`, `Accept-Ranges`, `416` for bad ranges), correct
`video/mp4` / `text/vtt` types, `nosniff`. This was checked against the running server with curl and in a browser seek,
and is covered by tests in `backend/tests/test_media.py`.

Path safety: refs must be relative, with no `..`, absolute paths, backslashes, drive colons or empty segments, an allowed
extension, and the resolved real path must stay inside `MEDIA_ROOT` (so symlink escapes are rejected).

## Remote (optional)

`video_ref` may be an `https://…mp4` URL only if its origin is listed in `TRUSTED_VIDEO_ORIGINS`
(comma-separated, set by the operator). The browser loads it directly; the backend never fetches it, so there is no
URL proxy. Subtitle tracks are loaded with `crossorigin`, so the remote host must send
`Access-Control-Allow-Origin` for your frontend origin to show subtitles; plain video playback does not need CORS. The
host must also support range requests for seeking. Remote availability is assumed from the trusted-origin check, not probed.

## Progress

The player saves position every ~10 s, on pause, on end, after seeks (debounced) and on page hide. Data is stored in
PostgreSQL, so refresh and backend restarts keep it. Resume happens after metadata loads and only from a valid position.
Client events are best effort; the server clamps to the catalog duration and marks completion at "ended" or ≥95%.

## Admin uploads (poster, MP4, WebVTT)

Administrators can upload files from **Admin → Edit/New movie → Media files**. Saving first stores the metadata, then
uploads each selected file with a progress bar. Customers and anonymous users get 401/403 from the backend; the CSRF
token and an allowed `Origin` are required, exactly like other mutations.

**Endpoints**: `GET /api/admin/upload-config` (limits) and `PUT /api/admin/movies/{id}/media/{poster|video|subtitle}?filename=…`.
The file is sent as the raw request body (not multipart) so the server can count bytes while reading and abort once the
limit is exceeded. The temporary file is deleted on every failure; the whole file is never held in RAM.

**Validation** (configurable limits: `MAX_POSTER_BYTES`, `MAX_VIDEO_BYTES`, `MAX_SUBTITLE_BYTES`):
- Extension allow-list *and* real content: PNG/JPEG/WebP magic bytes (SVG is refused), MP4 box structure
  (`ftyp` with an MP4 brand, `moov`, `mdat`, no truncation), and UTF-8 text starting with `WEBVTT`.
- This is structural validation only. It cannot prove the codecs play in every browser (use H.264 + AAC) or that you
  have the right to use the file.
- Rights/source text (≥ 5 characters) must be present on the movie before any upload is accepted.
- The client filename is never used for storage. Files are saved as `uploads/<kind>/<random-hex>.<ext>`; the original
  name is stored only as display metadata in the `media_assets` table (no binary data in PostgreSQL).

**Replacement**: the old asset stays until the new file is validated, stored and the database row is committed. Only then
is the old file removed, and only if it was created by an upload (has a `media_assets` row) and no other movie still
references it. Hand-placed files (`demo/…`) and remote URLs are never deleted. Editing a reference by hand in the
“Advanced” section does not delete the previously uploaded file; it becomes an unreferenced orphan.
A crash mid-upload can leave a partial file in `media/.tmp`; it is safe to delete when the server is stopped.

### Local storage (default)
`STORAGE_BACKEND=local` writes into `MEDIA_ROOT` (default `backend\media`, git-ignored). Playback uses the existing
`/api/movies/{id}/video` endpoint, which supports HTTP byte ranges (`206`, `416`); tests verify seeking on uploaded files.

### S3-compatible object storage (optional, for hosting)
```
STORAGE_BACKEND=s3
S3_BUCKET=my-bucket
S3_REGION=us-east-1
S3_ENDPOINT_URL=            # empty for AWS; set for R2/B2/MinIO
S3_ACCESS_KEY_ID=...        # backend-only secret, never sent to the browser
S3_SECRET_ACCESS_KEY=...
S3_PUBLIC_BASE_URL=         # optional CDN/public base URL
```
- **Credentials** live only in the backend environment. The browser uploads to the backend, never directly to the bucket.
- **Permissions**: the backend credentials need `s3:PutObject`, `s3:DeleteObject` and `s3:GetObject` on the bucket.
  Keep the bucket **private** unless you set `S3_PUBLIC_BASE_URL` to a public/CDN origin.
- **URLs**: with no public base URL the API returns presigned GET URLs valid for `S3_URL_EXPIRY_SECONDS` (6 h). A viewing
  session that outlasts the URL may fail on later seeks until the page is reloaded.
- **Browser CORS** on the bucket: allow your frontend origin, methods `GET` and `HEAD`, request header `Range`, and expose
  `Content-Range`, `Accept-Ranges`, `Content-Length`. CORS is needed for subtitles and poster images fetched with
  `crossorigin`; plain `<video>` playback does not need it but seeking requires the host to answer range requests
  (AWS S3, R2, B2 and MinIO do).
- Object-store availability is assumed from the stored reference and is not probed. The backend never proxies or
  fetches object URLs.
- Automated S3 tests use `moto` (a mock); they do **not** prove behaviour against a real provider.

### Hosting and licensing
- Hosted servers often have **ephemeral disks**: local uploads vanish on redeploy. Use a persistent volume or S3 storage.
- **Check the current free-tier storage, bandwidth, upload-size and request-timeout limits** of any host/object store
  before deploying; video can exceed them quickly. This project does not provision or recommend any paid service.
- You are responsible for owning, licensing, or verifying public-domain status for everything you upload, and for any
  required attribution (record it in the rights/source field). MovieLens contains no videos.
- A browser may show a generic network error instead of the 413 message if the server refuses a huge body early; the form
  therefore checks size and extension against the configured limits before uploading. Reverse proxies may have their own
  body-size and timeout limits (e.g. nginx `client_max_body_size`).
