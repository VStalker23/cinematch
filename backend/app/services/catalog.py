"""Shared catalog queries and DTO construction."""

from sqlalchemy import Select, any_, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Movie, Rating, WatchProgress, WatchlistItem
from app.schemas import (
    Availability,
    MovieAdminOut,
    MovieDetail,
    MovieSummary,
    ProgressOut,
)
from app.services import media, storage


def rating_stats(db: Session, movie_ids: list[int]) -> dict[int, tuple[float, int]]:
    if not movie_ids:
        return {}
    rows = db.execute(
        select(Rating.movie_id, func.avg(Rating.value), func.count())
        .where(Rating.movie_id.in_(movie_ids))
        .group_by(Rating.movie_id)
    ).all()
    return {m: (round(float(avg), 2), n) for m, avg, n in rows}


def availability(movie: Movie, settings: Settings) -> Availability:
    playable, reason, kind = media.video_availability(movie, settings)
    return Availability(playable=playable, reason=reason, kind=kind)


def _object_url(ref: str | None, settings: Settings) -> str | None:
    """Direct browser URL for an object-storage reference (public base URL or presigned GET)."""
    if not ref or settings.storage_backend != "s3" or not storage.OBJECT_REF_RE.match(ref):
        return None
    try:
        return storage.get_storage(settings).public_url(ref)
    except storage.StorageError:
        return None


def _poster_links(movie: Movie, settings: Settings) -> tuple[str | None, str | None]:
    if storage.is_object_ref(movie.poster_ref):
        return None, _object_url(movie.poster_ref, settings)
    if media.resolve_local(movie.poster_ref, settings, media.POSTER_EXTENSIONS):
        return f"/movies/{movie.id}/poster", None
    return None, None


def summaries(db: Session, movies: list[Movie], settings: Settings) -> list[MovieSummary]:
    stats = rating_stats(db, [m.id for m in movies])
    out = []
    for m in movies:
        avg, count = stats.get(m.id, (None, 0))
        poster_path, poster_url = _poster_links(m, settings)
        out.append(
            MovieSummary(
                id=m.id,
                title=m.title,
                synopsis=m.synopsis,
                release_year=m.release_year,
                genres=list(m.genres or []),
                language=m.language,
                poster_path=poster_path,
                poster_url=poster_url,
                availability=availability(m, settings),
                average_rating=avg,
                rating_count=count,
            )
        )
    return out


def detail(db: Session, movie: Movie, settings: Settings, user_id: int | None) -> MovieDetail:
    base = summaries(db, [movie], settings)[0]
    kind = base.availability.kind
    if storage.is_object_ref(movie.subtitle_ref):
        subtitle_url = _object_url(movie.subtitle_ref, settings)
        has_subtitle = False
    else:
        subtitle_url = None
        has_subtitle = bool(media.resolve_local(movie.subtitle_ref, settings, media.SUBTITLE_EXTENSIONS))
    result = MovieDetail(
        **base.model_dump(),
        rights_source=movie.rights_source,
        duration_seconds=movie.duration_seconds,
        video_url=(
            movie.video_ref if kind == "remote" else _object_url(movie.video_ref, settings) if kind == "object" else None
        ),
        video_path=f"/movies/{movie.id}/video" if kind == "local" else None,
        subtitle_path=f"/movies/{movie.id}/subtitles" if has_subtitle else None,
        subtitle_url=subtitle_url,
    )
    if user_id is not None:
        rating = db.scalar(
            select(Rating.value).where(Rating.user_id == user_id, Rating.movie_id == movie.id)
        )
        result.my_rating = rating
        result.in_watchlist = (
            db.get(WatchlistItem, (user_id, movie.id)) is not None
        )
        progress = db.get(WatchProgress, (user_id, movie.id))
        result.progress = ProgressOut.model_validate(progress) if progress else None
    return result


def admin_out(movie: Movie, settings: Settings) -> MovieAdminOut:
    out = MovieAdminOut.model_validate(movie)
    out.availability = availability(movie, settings)
    return out


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def catalog_query(q: str | None, genre: str | None) -> Select:
    stmt = select(Movie).where(Movie.is_active.is_(True))
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(Movie.title.ilike(pattern, escape="\\") | Movie.synopsis.ilike(pattern, escape="\\"))
    if genre and genre.strip():
        stmt = stmt.where(genre.strip().lower() == any_(Movie.genres))
    return stmt
