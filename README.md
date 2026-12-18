# CineMatch

CineMatch is a portfolio movie-catalog application for exploring films and watching authorized
videos. It combines a responsive streaming-style interface with explainable content-based
recommendations, personal watchlists and saved playback.

**Stack:** React 19, JavaScript, Vite and plain CSS; FastAPI and Pydantic; PostgreSQL, SQLAlchemy
and Alembic; scikit-learn, SciPy and NumPy for recommendations. pandas is used by the optional
offline evaluation script. The backend uses Argon2 password hashing and boto3 for optional
S3-compatible storage.

## Features

- Browse a paginated catalog, search titles and synopses, filter by genre, and view movie details.
- Register, sign in and out using an HttpOnly session cookie; maintain a watchlist and one editable
  1–5 rating per movie. Playback position is saved per user and can be resumed.
- Get similar movies and recommendations based on TF-IDF synopsis/genre similarity and positive
  ratings. Reasons are derived from ratings and shared metadata. New users can select favorite
  genres; without usable preferences, most-rated or newest suggestions are explicitly labeled
  non-personalized. Rated movies are excluded.
- Administrators create and edit movies, set rights information, and upload posters, MP4 video and
  optional WebVTT subtitles. Uploads show progress and can be previewed.
- Public catalog pages and recommendations show **active** movies only. Administrators can edit
  inactive/archived entries and reactivate them; archiving does not delete associated user data.

New installations start with an **empty catalog**. No video files or existing database records are
included in a clone. An administrator must create movies and supply media they are authorized to
use. MovieLens contains no playable movies and is used only for the separate optional evaluation.

## Screenshots

Captured from the running application. Most use a 1440 × 900 viewport; the player image was
captured separately. The animation filter excludes legacy fictional titles. Recommendations and
list entries reflect the account and catalog at capture time, not preloaded sample data. See
[media credits](#media-credits) before reusing screenshots.

| Catalog | Movie details |
| --- | --- |
| ![Catalog filtered to animation](screenshots/catalog.png) | ![Movie details](screenshots/movie-details.png) |
| Player | Recommendations |
| ![Movie player](screenshots/movie-player.png) | ![Rating-based recommendations](screenshots/recommendations.png) |
| My List | Admin media uploads |
| ![Watchlist and continue watching](screenshots/my-list.png) | ![Admin upload controls](screenshots/admin-uploads.png) |

## Architecture

```text
React + Vite  ── credentialed HTTP ──>  FastAPI  ── SQLAlchemy ──> PostgreSQL
                                             ├── TF-IDF recommendations
                                             ├── local media directory
                                             └── optional S3-compatible storage
```

`backend/app/routers` contains API routes, `backend/app/services` contains recommendation and media
logic, and `backend/alembic` contains migrations. `frontend/src` contains the UI and centralized
API client. See [architecture](docs/ARCHITECTURE.md).

### API overview

All paths start with `/api`. Interactive documentation is at `http://localhost:8000/docs`.

| Endpoints | Purpose |
| --- | --- |
| `POST /auth/register`, `/auth/login`, `/auth/logout`; `GET /auth/me`; `PUT /auth/preferences` | Sessions and favorite genres |
| `GET /movies`, `/genres`, `/movies/{id}`, `/movies/{id}/similar`, `/recommendations` | Catalog, search, filters and recommendations |
| `GET /movies/{id}/video`, `/poster`, `/subtitles` | Local media for active movies |
| `GET /me/watchlist`, `/me/ratings`, `/me/progress/{id}`, `/me/continue-watching` | The current user's data |
| `PUT`/`DELETE /me/watchlist/{id}`, `/me/ratings/{id}`; `PUT /me/progress/{id}` | Update the current user's data |
| `GET`/`POST /admin/movies`; `PUT /admin/movies/{id}` | Admin catalog management |
| `GET /admin/upload-config`; `PUT /admin/movies/{id}/media/{kind}` | Admin upload limits and raw-body uploads (`poster`, `video`, `subtitle`) |
| `GET /health` | Database health check |

Sessions are stored in PostgreSQL. Cookie-authenticated mutations require the CSRF token returned
by authentication; browser origins are restricted by configured CORS/Origin settings. Admin
permissions and ownership are enforced on the server. No authentication token is stored in
localStorage. Local media endpoints themselves are public for active movies.

## Local setup: Windows PowerShell

Prerequisites: Python 3.12, Node.js 22, PostgreSQL 14 or newer, and npm. The example uses a database
named `CineMatch`; pgAdmin is a GUI for PostgreSQL, not the database server. Commands below assume a
fresh checkout; replace `C:\path\to\cinematch` with your actual path.

### 1. Create a database

In pgAdmin, connect to your PostgreSQL server and create a database named `CineMatch`, owned by a
role you control. Alternatively, using `psql` from your PostgreSQL installation:

```powershell
'CREATE DATABASE "CineMatch";' | psql -U postgres -d postgres
```

Use the correct server port and a role with permission to create tables. Set its password privately
in pgAdmin or PostgreSQL; do not put real passwords in source files or commit them.

Optional: [Docker Compose](docker-compose.yml) starts PostgreSQL with a persistent volume and
health check; it has not been verified here. Set `POSTGRES_PASSWORD` privately in the shell before
`docker compose up -d db`.

### 2. Configure and start the backend

```powershell
Set-Location C:\path\to\cinematch\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

In `backend\.env`, set `DATABASE_URL` to your own connection, for example:

```dotenv
DATABASE_URL=postgresql+psycopg://YOUR_DB_USER:URL_ENCODED_PASSWORD@localhost:5432/CineMatch
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
MEDIA_ROOT=./media
STORAGE_BACKEND=local
```

These are placeholders, not credentials. Percent-encode special characters in the database
username/password and use your actual PostgreSQL port and database name. See
[`backend/.env.example`](backend/.env.example) for all settings.

```powershell
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.cli create-admin --email you@example.com
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

The admin command prompts for a private password of at least 12 characters. If the email already
exists, it **promotes that account and resets its password**. Public registration never grants
admin rights. Health check: `http://localhost:8000/api/health`.

### 3. Configure and start the frontend

Open another PowerShell terminal:

```powershell
Set-Location C:\path\to\cinematch\frontend
npm ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm run dev
```

Open `http://localhost:5173`, sign in as the administrator, open **Admin**, create a movie, enter
its actual rights/source information, and choose an authorized poster, MP4 and optional `.vtt`.
Save, review the upload results and preview playback. Record required film and image attribution.

### Environment loading and storage

The backend's Pydantic settings automatically read `backend\.env` using a path relative to the
backend, regardless of the current working directory. Process environment variables take
precedence. Alembic normally uses the same settings; tests explicitly override the database URL.
`CINEMATCH_ADMIN_PASSWORD` can provide the CLI password non-interactively; avoid leaving it in the
shell environment.

Vite reads `frontend\.env` when started from the frontend project. `VITE_API_URL` defaults to
`http://localhost:8000/api`; restart Vite after changing it. `VITE_` variables are exposed to the
browser and must never contain secrets. Never commit either real `.env` file.

| Backend setting | Purpose |
| --- | --- |
| `DATABASE_URL`, `CORS_ORIGINS` | PostgreSQL connection and allowed browser origins |
| `SESSION_TTL_HOURS`, `SESSION_COOKIE_NAME`, `COOKIE_SECURE`, `COOKIE_SAMESITE` | Session lifetime and cookie policy |
| `MEDIA_ROOT`, `TRUSTED_VIDEO_ORIGINS` | Local media directory and allowed remote HTTPS video origins |
| `MAX_POSTER_BYTES`, `MAX_VIDEO_BYTES`, `MAX_SUBTITLE_BYTES` | Upload size limits |
| `STORAGE_BACKEND` | `local` (default) or `s3` |
| `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_KEY_PREFIX` | Object storage configuration |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Backend-only object storage credentials |
| `S3_PUBLIC_BASE_URL`, `S3_URL_EXPIRY_SECONDS` | Public/CDN base URL or presigned URL lifetime |

Local uploads go under `backend\media` by default; local MP4 playback supports byte ranges for
seeking. S3-compatible storage is optional and not needed locally: media URLs are either
short-lived presigned URLs or generated from an explicitly configured public base URL. For hosting,
provide durable storage, bucket permissions, browser CORS and range support; ephemeral disks lose
uploads. Check host and storage quotas and upload timeouts before deploying. Real providers have
not been verified by the automated S3 mock tests. See [media and playback](docs/MEDIA.md).

## Media credits

Videos and posters are **not included** in Git. These films are examples of content an
administrator can independently obtain and upload, not records that a fresh clone will contain.

- **Big Buck Bunny** (2008), © 2008 Blender Foundation. [Project and licensing](https://peach.blender.org/about/) ·
  [official downloads](https://peach.blender.org/download/) ·
  [poster source](https://commons.wikimedia.org/wiki/File:Big_buck_bunny_poster_big.jpg) ·
  [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
  Keep the entire credit roll when showing the film. For excerpts, the project requests
  “© 2008 Blender Foundation / www.bigbuckbunny.org”.
- **Sintel** (2010), © Blender Foundation. [Project and licensing](https://durian.blender.org/sharing/) ·
  [official downloads](https://durian.blender.org/download/) ·
  [poster source](https://commons.wikimedia.org/wiki/File:Sintel_poster.jpg) ·
  [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
  Keep the entire credits scroll when redistributing or showing the film; for other uses credit
  “© Blender Foundation | durian.blender.org”.

Download an authorized MP4 from the respective project or linked download source, check its
current license and keep its credits intact, then create the movie and upload it through Admin.
The application accepts MP4, not MKV; subtitles must be WebVTT rather than SRT. Do not bypass
access controls or assume MovieLens supplies films.

The screenshots show resized/cropped versions of the credited posters and a still from
*Big Buck Bunny*. The local Bunny poster matches the Commons 960px rendition; the Sintel poster
matches its Commons original. The project licenses exclude logos and trademarks; the
[Sintel poster page](https://commons.wikimedia.org/wiki/File:Sintel_poster.jpg) also flags
non-free elements. Review those restrictions and attribution before reusing the screenshots.
All trademarks remain with their owners; no endorsement is implied.

## Tests and checks

Backend tests create, migrate and drop a uniquely named **disposable PostgreSQL database**. They
never use the configured development `DATABASE_URL`. Install the development requirements and
either let `pgserver` start a temporary server or provide `TEST_DATABASE_URL` for a PostgreSQL
server on which the test role can create databases. Do not point it at a server where that is not
permitted. Missing PostgreSQL prerequisites cause a failure, not a silent skip.

```powershell
Set-Location C:\path\to\cinematch\backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q -rs

Set-Location C:\path\to\cinematch\frontend
npm run lint
npm run build
```

Tests use the ASGI test client and mocked S3; they are not browser or real-provider integration
tests. The symlink test can skip on Windows when the account cannot create symlinks.
[GitHub Actions](.github/workflows/ci.yml) is configured to run backend tests with PostgreSQL and
frontend lint/build; configuration alone does not mean the workflow has passed on GitHub.

## Optional legacy maintenance

Existing installations may have historical fictional seed entries. Preview the conservative
archive operation first:

```powershell
Set-Location C:\path\to\cinematch\backend
.\.venv\Scripts\python -m app.cli archive-fictional-seeds
```

After reviewing the report and backing up the database, explicitly apply if desired:

```powershell
.\.venv\Scripts\python -m app.cli archive-fictional-seeds --apply
```

Only active, unchanged historical entries without an existing legacy video file qualify. Modified
or ambiguous entries are skipped for review. Run on the server with the correct `MEDIA_ROOT`
mounted and avoid concurrent edits. No movie rows, user data or media files are deleted. Do not
remove or rename `backend\media\demo`; existing media may still reference it.

## Limitations

This is not production-ready. There is no password reset, email verification, login rate limiting,
malware scanning, DRM, transcoding, HLS, resumable upload or payment system. MP4 validation is
structural, not a guarantee of codec compatibility or rights. Local active-movie media is public,
and remote/object availability is not probed. Presigned URLs expire. Recommendation quality depends
on available metadata and ratings and has not been evaluated on real data. Real MovieLens scores
have not been reported; see [recommendations and evaluation](docs/RECOMMENDATIONS.md).

Production deployment would require HTTPS, secure cookie/CORS settings, persistent PostgreSQL and
media storage, backups, appropriate access controls, upload limits/timeouts, monitoring and
independent security and accessibility review. See [security](docs/SECURITY.md) and
[limitations](docs/LIMITATIONS.md).
# cinematch
