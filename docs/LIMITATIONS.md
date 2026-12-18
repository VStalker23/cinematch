# Limitations and future work

**Limitations**
- Not production-ready; no load, accessibility-audit, or security testing beyond the included tests.
- No login rate limiting, email verification, or password reset.
- Media endpoints are public for active movies (video access is not tied to login).
- Single in-process recommender cache (per worker); fine for one process, not for scaled deployments.
- Recommendation quality depends on catalog metadata and member ratings; it has not been evaluated on real data.
- Only MP4 and WebVTT; no adaptive bitrate.
- Verified by hand in one Chromium-based browser only; no automated browser tests.
- `docker-compose.yml` and the GitHub Actions workflow were written but **not run** (no Docker locally; CI not yet executed).
- The sample video used during development was a self-generated test pattern and is not distributed.

**Possible future work (not implemented)**: HLS transcoding, DRM, payments, large/resumable uploads, rate limiting,
password reset, refresh-token-free session rotation, server-side recommendation cache sharing, browser end-to-end tests.

**Uploads**: single-request uploads only (no resumable/chunked uploads, no transcoding or HLS), structural MP4 checks
only, no malware scanning, orphaned files after manual reference edits, presigned URLs expire, and S3 support is tested
only against a mock.
