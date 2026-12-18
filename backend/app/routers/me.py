from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import Movie, Rating, WatchProgress, WatchlistItem
from app.schemas import ContinueItem, MovieSummary, ProgressIn, ProgressOut, RatingIn, RatingOut
from app.security import CurrentUser
from app.services import catalog

router = APIRouter(prefix="/me", tags=["me"])
DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]

COMPLETE_FRACTION = 0.95
MIN_CONTINUE_SECONDS = 5


def _movie_or_404(db: Session, movie_id: int) -> Movie:
    movie = db.get(Movie, movie_id)
    if movie is None or not movie.is_active:
        raise HTTPException(404, "Movie not found")
    return movie


# ---------- watchlist ----------
@router.get("/watchlist", response_model=list[MovieSummary])
def get_watchlist(ctx: CurrentUser, db: DB, settings: Cfg):
    movies = db.scalars(
        select(Movie)
        .join(WatchlistItem, WatchlistItem.movie_id == Movie.id)
        .where(WatchlistItem.user_id == ctx.user.id, Movie.is_active.is_(True))
        .order_by(WatchlistItem.added_at.desc())
    ).all()
    return catalog.summaries(db, list(movies), settings)


@router.put("/watchlist/{movie_id}", status_code=204)
def add_to_watchlist(movie_id: int, ctx: CurrentUser, db: DB):
    _movie_or_404(db, movie_id)
    db.execute(
        insert(WatchlistItem).values(user_id=ctx.user.id, movie_id=movie_id).on_conflict_do_nothing()
    )
    db.commit()


@router.delete("/watchlist/{movie_id}", status_code=204)
def remove_from_watchlist(movie_id: int, ctx: CurrentUser, db: DB):
    db.execute(
        delete(WatchlistItem).where(
            WatchlistItem.user_id == ctx.user.id, WatchlistItem.movie_id == movie_id
        )
    )
    db.commit()


# ---------- ratings ----------
@router.get("/ratings", response_model=list[RatingOut])
def get_ratings(ctx: CurrentUser, db: DB):
    rows = db.execute(
        select(Rating.movie_id, Rating.value).where(Rating.user_id == ctx.user.id).order_by(Rating.movie_id)
    ).all()
    return [RatingOut(movie_id=m, value=v) for m, v in rows]


@router.put("/ratings/{movie_id}", response_model=RatingOut)
def put_rating(movie_id: int, body: RatingIn, ctx: CurrentUser, db: DB):
    _movie_or_404(db, movie_id)
    stmt = insert(Rating).values(user_id=ctx.user.id, movie_id=movie_id, value=body.value)
    db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_rating_user_movie", set_={"value": body.value, "updated_at": stmt.excluded.updated_at}
        )
    )
    db.commit()
    return RatingOut(movie_id=movie_id, value=body.value)


@router.delete("/ratings/{movie_id}", status_code=204)
def delete_rating(movie_id: int, ctx: CurrentUser, db: DB):
    db.execute(delete(Rating).where(Rating.user_id == ctx.user.id, Rating.movie_id == movie_id))
    db.commit()


# ---------- viewing progress ----------
@router.get("/progress/{movie_id}", response_model=ProgressOut | None)
def get_progress(movie_id: int, ctx: CurrentUser, db: DB):
    progress = db.get(WatchProgress, (ctx.user.id, movie_id))
    return ProgressOut.model_validate(progress) if progress else None


@router.put("/progress/{movie_id}", response_model=ProgressOut)
def put_progress(movie_id: int, body: ProgressIn, ctx: CurrentUser, db: DB):
    movie = _movie_or_404(db, movie_id)
    existing = db.get(WatchProgress, (ctx.user.id, movie_id))
    # Catalog duration is authoritative; client-reported duration is only a best-effort fallback.
    duration = movie.duration_seconds or body.duration_seconds or (existing.duration_seconds if existing else None)
    position = body.position_seconds
    if duration:
        position = min(position, duration)
    completed = body.ended or bool(duration and position / duration >= COMPLETE_FRACTION)
    if body.ended and duration:
        position = duration
    stmt = insert(WatchProgress).values(
        user_id=ctx.user.id,
        movie_id=movie_id,
        position_seconds=position,
        duration_seconds=duration,
        completed=completed,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "movie_id"],
        set_={
            "position_seconds": position,
            "duration_seconds": duration,
            "completed": completed,
            "updated_at": stmt.excluded.updated_at,
        },
    ).returning(WatchProgress)
    row = db.execute(stmt, execution_options={"populate_existing": True}).scalar_one()
    db.commit()
    return ProgressOut.model_validate(row)


@router.get("/continue-watching", response_model=list[ContinueItem])
def continue_watching(ctx: CurrentUser, db: DB, settings: Cfg):
    rows = db.execute(
        select(Movie, WatchProgress)
        .join(WatchProgress, WatchProgress.movie_id == Movie.id)
        .where(
            WatchProgress.user_id == ctx.user.id,
            WatchProgress.completed.is_(False),
            WatchProgress.position_seconds >= MIN_CONTINUE_SECONDS,
            Movie.is_active.is_(True),
        )
        .order_by(WatchProgress.updated_at.desc())
        .limit(20)
    ).all()
    summaries = {s.id: s for s in catalog.summaries(db, [m for m, _ in rows], settings)}
    return [ContinueItem(movie=summaries[m.id], progress=ProgressOut.model_validate(p)) for m, p in rows]
