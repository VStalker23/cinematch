# Architecture

```
React (Vite) ──fetch, credentials: include──▶ FastAPI ──SQLAlchemy──▶ PostgreSQL
                                                 │
                                                 ├─ services/recommender.py  (pandas + scikit-learn, cached in memory)
                                                 └─ services/media.py        (safe path resolution, availability)
```

**Backend (`backend/app`)**
- `routers/` thin HTTP layer: `auth`, `catalog` (public catalog, recommendations, media), `me`
  (watchlist, ratings, progress), `admin`.
- `services/` business logic; recommendation code has no HTTP dependencies.
- `schemas.py` Pydantic DTOs; ORM objects are never returned directly.
- `models.py` User, AuthSession, Movie, WatchlistItem, Rating, WatchProgress. Unique constraints
  enforce one rating per (user, movie), one watchlist row and one progress row per (user, movie).
- `alembic/` schema migrations (`alembic upgrade head`).
- `cli.py` provides `create-admin` and a dry-run-first legacy archive command; `seed.py` retains
  historical definitions for conservative matching, not catalog creation.

**Frontend (`frontend/src`)**
- `api.js` is the only place that calls `fetch` (uses `VITE_API_URL`, keeps the CSRF token in memory).
- `auth.jsx` session context, `hooks.js` data hooks, `pages/` routes, `components/` UI, `styles.css` plain CSS.

**Endpoints (prefix `/api`)**: `/auth/{register,login,logout,me,preferences}`, `/movies`, `/genres`,
`/movies/{id}[/similar|/video|/subtitles|/poster]`, `/recommendations`,
`/me/{watchlist,ratings,progress,continue-watching}`, `/admin/movies`, `/health`.

## Media storage
`services/storage.py` defines a `Storage` interface with `LocalStorage` (under `MEDIA_ROOT`) and `S3Storage` (boto3).
`services/uploads.py` validates files; `routers/admin.py` streams the body to a temp file, validates, stores, then commits
the reference and a `media_assets` row in one transaction (deleting the new object if that fails) before removing any
replaced asset. Local files are served by the range-aware media endpoints; S3 assets are served directly via URLs.
