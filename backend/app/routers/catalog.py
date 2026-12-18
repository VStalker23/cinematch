from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import Movie
from app.schemas import MovieDetail, MoviePage, Recommendation, RecommendationSet
from app.security import OptionalUser
from app.services import catalog, media, recommender

router = APIRouter(tags=["catalog"])
DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]


def _active_movie(db: Session, movie_id: int) -> Movie:
    movie = db.get(Movie, movie_id)
    if movie is None or not movie.is_active:
        raise HTTPException(404, "Movie not found")
    return movie


@router.get("/movies", response_model=MoviePage)
def list_movies(
    db: DB,
    settings: Cfg,
    q: Annotated[str | None, Query(max_length=100)] = None,
    genre: Annotated[str | None, Query(max_length=40)] = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 12,
):
    stmt = catalog.catalog_query(q, genre)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    movies = db.scalars(
        stmt.order_by(Movie.release_year.desc().nulls_last(), Movie.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return MoviePage(
        items=catalog.summaries(db, list(movies), settings), total=total, page=page, page_size=page_size
    )


@router.get("/genres", response_model=list[str])
def list_genres(db: DB):
    return list(
        db.scalars(
            select(func.unnest(Movie.genres).label("g"))
            .where(Movie.is_active.is_(True))
            .group_by("g")
            .order_by("g")
        )
    )


@router.get("/movies/{movie_id}", response_model=MovieDetail)
def movie_detail(movie_id: int, db: DB, settings: Cfg, ctx: OptionalUser):
    movie = _active_movie(db, movie_id)
    return catalog.detail(db, movie, settings, ctx.user.id if ctx else None)


@router.get("/movies/{movie_id}/similar", response_model=list[Recommendation])
def similar(movie_id: int, db: DB, settings: Cfg):
    _active_movie(db, movie_id)
    hits = recommender.similar_movies(recommender.get_index(db), movie_id)
    by_id = {m.id: m for m in db.scalars(select(Movie).where(Movie.id.in_([h[0] for h in hits])))}
    summaries = {s.id: s for s in catalog.summaries(db, list(by_id.values()), settings)}
    return [Recommendation(movie=summaries[mid], score=score, reasons=reasons) for mid, score, reasons in hits]


@router.get("/recommendations", response_model=RecommendationSet)
def recommendations(db: DB, settings: Cfg, ctx: OptionalUser):
    result = recommender.recommend(db, ctx.user if ctx else None)
    by_id = {m.id: m for m in db.scalars(select(Movie).where(Movie.id.in_([i[0] for i in result.items])))}
    summaries = {s.id: s for s in catalog.summaries(db, list(by_id.values()), settings)}
    return RecommendationSet(
        mode=result.mode,
        personalized=result.personalized,
        label=result.label,
        items=[
            Recommendation(movie=summaries[mid], score=score, reasons=reasons)
            for mid, score, reasons in result.items
        ],
    )


def _serve(movie: Movie, ref: str | None, allowed: set[str], settings: Settings) -> FileResponse:
    path = media.resolve_local(ref, settings, allowed)
    if path is None:
        raise HTTPException(404, "Media not available")
    # FileResponse implements HTTP Range / 206 handling and sets Accept-Ranges.
    return FileResponse(
        path,
        media_type=media.media_type(path),
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get("/movies/{movie_id}/video")
def stream_video(movie_id: int, db: DB, settings: Cfg):
    movie = _active_movie(db, movie_id)
    return _serve(movie, movie.video_ref, media.VIDEO_EXTENSIONS, settings)


@router.get("/movies/{movie_id}/subtitles")
def subtitles(movie_id: int, db: DB, settings: Cfg):
    movie = _active_movie(db, movie_id)
    return _serve(movie, movie.subtitle_ref, media.SUBTITLE_EXTENSIONS, settings)


@router.get("/movies/{movie_id}/poster")
def poster(movie_id: int, db: DB, settings: Cfg):
    movie = _active_movie(db, movie_id)
    return _serve(movie, movie.poster_ref, media.POSTER_EXTENSIONS, settings)
