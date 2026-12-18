# Security assumptions

- **Passwords**: Argon2id via `pwdlib`. Login returns a generic error and does equal-cost hashing for unknown emails.
- **Sessions**: opaque random token in an `HttpOnly` cookie; only its SHA-256 is stored in PostgreSQL with an
  expiry (`SESSION_TTL_HOURS`). Expired sessions are rejected and deleted. Logout deletes the row.
  Set `COOKIE_SECURE=true` when serving over HTTPS. Nothing auth-related is stored in localStorage; the CSRF
  token lives only in JS memory.
- **CSRF**: every unsafe method on an authenticated endpoint requires an `X-CSRF-Token` header matching the
  session's token. Unsafe requests with an `Origin` not in `CORS_ORIGINS` are also rejected.
- **CORS**: credentialed only for origins listed in `CORS_ORIGINS`.
- **Authorization**: every `/me/*` query is scoped to the session user; `/admin/*` requires `is_admin`.
  Registration can never set `is_admin`; admins are created only with `python -m app.cli create-admin`.
- **Input handling**: titles/synopses are plain text (rendered by React as text, control characters rejected);
  progress values are validated (finite, non-negative, clamped to catalog duration).
- **Media**: see [MEDIA.md](MEDIA.md). Path traversal and symlink escapes are blocked; the backend never fetches remote URLs.

Known gaps (not production-ready): no login rate limiting or lockout, no email verification or password
reset, media endpoints are public for active movies, no security headers on the frontend host, no audit
logging, no independent security review.

## Uploads
Upload endpoints are admin-only (session + CSRF + Origin check, enforced server-side). Content is verified by magic
bytes/structure, never by client MIME or filename; SVG is rejected; storage names are random; sizes are capped while
streaming. S3 credentials stay on the backend and the bucket should be private (presigned URLs) unless you deliberately
use a public base URL. Uploaded media is served publicly for active movies, like other media. There is no malware
scanning, and MP4 validation is structural only.
