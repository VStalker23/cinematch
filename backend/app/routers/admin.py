import hashlib
import logging
import os
import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import MediaAsset, Movie
from app.schemas import (
    MovieAdminIn,
    MovieAdminOut,
    UploadConfig,
    UploadedAsset,
    UploadLimits,
    UploadResult,
)
from app.security import AdminUser
from app.services import catalog, recommender, storage, uploads

log = logging.getLogger("cinematch.admin")

router = APIRouter(prefix="/admin", tags=["admin"])
DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]
MediaKind = Literal["poster", "video", "subtitle"]
REF_FIELDS = {"poster": "poster_ref", "video": "video_ref", "subtitle": "subtitle_ref"}
WRITE_CHUNK = 1024 * 1024


def _reject_forged_object_refs(data: dict, current: Movie | None) -> None:
    """Object-storage references may only come from a successful upload, never from the metadata form."""
    for field in REF_FIELDS.values():
        ref = data.get(field)
        if storage.is_object_ref(ref) and (current is None or getattr(current, field) != ref):
            raise HTTPException(422, f"{field}: object-storage references can only be created by uploading a file")


@router.get("/movies", response_model=list[MovieAdminOut])
def list_all(_: AdminUser, db: DB, settings: Cfg):
    return [catalog.admin_out(m, settings) for m in db.scalars(select(Movie).order_by(Movie.id))]


@router.post("/movies", response_model=MovieAdminOut, status_code=201)
def create_movie(body: MovieAdminIn, _: AdminUser, db: DB, settings: Cfg):
    data = body.model_dump()
    _reject_forged_object_refs(data, None)
    movie = Movie(**data)
    db.add(movie)
    db.commit()
    recommender.invalidate_cache()
    return catalog.admin_out(movie, settings)


@router.put("/movies/{movie_id}", response_model=MovieAdminOut)
def update_movie(movie_id: int, body: MovieAdminIn, _: AdminUser, db: DB, settings: Cfg):
    movie = db.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(404, "Movie not found")
    data = body.model_dump()
    _reject_forged_object_refs(data, movie)
    for key, value in data.items():
        setattr(movie, key, value)
    db.commit()
    recommender.invalidate_cache()
    return catalog.admin_out(movie, settings)


# ---------- uploads ----------
@router.get("/upload-config", response_model=UploadConfig)
def upload_config(_: AdminUser, settings: Cfg):
    return UploadConfig(
        storage=settings.storage_backend,
        min_rights_length=uploads.MIN_RIGHTS_LENGTH,
        limits=[
            UploadLimits(kind=kind, max_bytes=uploads.limit_for(kind, settings), extensions=sorted(spec.extensions))
            for kind, spec in uploads.KINDS.items()
        ],
    )


async def _receive(request: Request, tmp_dir: Path, limit: int, label: str) -> tuple[Path, int, str]:
    """Stream the request body to a temp file, hashing as we go and aborting as soon as the limit is exceeded."""
    fd, name = tempfile.mkstemp(dir=tmp_dir, prefix="upload-", suffix=".part")
    path = Path(name)
    digest = hashlib.sha256()
    size = 0
    buffer = bytearray()
    try:
        with os.fdopen(fd, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise uploads.UploadError(
                        f"The file is larger than the {uploads.human_size(limit)} limit for a {label}.", 413
                    )
                digest.update(chunk)
                buffer += chunk
                if len(buffer) >= WRITE_CHUNK:
                    await run_in_threadpool(out.write, bytes(buffer))
                    buffer.clear()
            if buffer:
                await run_in_threadpool(out.write, bytes(buffer))
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path, size, digest.hexdigest()


def release_asset(db: Session, store: storage.Storage, ref: str | None) -> bool:
    """Delete an uploaded asset once no movie references it. Hand-placed, seeded and remote media are never touched."""
    if not ref:
        return False
    asset = db.scalar(select(MediaAsset).where(MediaAsset.ref == ref))
    if asset is None or asset.storage != store.name:
        return False
    in_use = db.scalar(
        select(func.count())
        .select_from(Movie)
        .where(or_(Movie.poster_ref == ref, Movie.video_ref == ref, Movie.subtitle_ref == ref))
    )
    if in_use:
        return False
    try:
        store.delete(ref)
    except storage.StorageError:
        log.exception("Could not delete replaced asset %s; it stays recorded for a later cleanup", ref)
        return False
    db.delete(asset)
    db.commit()
    return True


def _commit_upload(
    db: Session,
    store: storage.Storage,
    movie_id: int,
    kind: str,
    ref: str,
    validated: uploads.Validated,
    size: int,
    sha256: str,
    filename: str | None,
    user_id: int,
) -> tuple[Movie, str | None, list[str]]:
    """Point the movie at the new asset. Runs only after the file validated and was stored."""
    warnings: list[str] = []
    try:
        movie = db.get(Movie, movie_id, with_for_update=True, populate_existing=True)
        if movie is None:
            raise HTTPException(404, "Movie not found")
        field = REF_FIELDS[kind]
        old_ref = getattr(movie, field)
        setattr(movie, field, ref)
        if kind == "video":
            if validated.duration_seconds:
                movie.duration_seconds = validated.duration_seconds
            else:
                warnings.append("The video duration could not be read; check the Duration field before publishing.")
        db.add(
            MediaAsset(
                kind=kind, storage=store.name, ref=ref, content_type=validated.content_type,
                size_bytes=size, sha256=sha256, original_filename=filename, uploaded_by=user_id,
            )
        )
        db.commit()
    except BaseException:
        db.rollback()
        try:
            store.delete(ref)  # the database never learned about this object, so remove it
        except storage.StorageError:
            log.exception("Could not remove %s after a failed database update", ref)
        raise
    return movie, old_ref, warnings


@router.put("/movies/{movie_id}/media/{kind}", response_model=UploadResult)
async def upload_media(
    movie_id: int,
    kind: MediaKind,
    request: Request,
    admin: AdminUser,
    db: DB,
    settings: Cfg,
    filename: Annotated[str | None, Query(max_length=300)] = None,
):
    """Upload or replace a movie's poster, MP4 video or WebVTT subtitles.

    The raw file is the request body (not multipart) so it can be streamed to disk and cut off at the size limit.
    The filename query parameter is only used to check the extension and is stored as display metadata.
    """
    spec = uploads.KINDS[kind]
    limit = uploads.limit_for(kind, settings)
    try:
        store = storage.get_storage(settings)
    except storage.StorageError as exc:
        raise HTTPException(503, str(exc)) from exc

    movie = await run_in_threadpool(db.get, Movie, movie_id)
    if movie is None:
        raise HTTPException(404, "Movie not found")
    if len((movie.rights_source or "").strip()) < uploads.MIN_RIGHTS_LENGTH:
        raise HTTPException(
            422,
            "Add content rights / source attribution to this movie and save it before uploading media.",
        )
    await run_in_threadpool(db.rollback)  # do not hold a database connection while the file uploads

    clean_name = uploads.clean_filename(filename)
    try:
        uploads.check_filename_extension(kind, clean_name)
    except uploads.UploadError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, f"The file is larger than the {uploads.human_size(limit)} limit for a {spec.label}.")

    try:
        tmp_dir = await run_in_threadpool(store.temp_dir)
        tmp_path, size, sha256 = await _receive(request, tmp_dir, limit, spec.label)
    except uploads.UploadError as exc:
        raise HTTPException(exc.status, exc.message) from exc

    try:
        if size == 0:
            raise uploads.UploadError("The uploaded file is empty.")
        validated = await run_in_threadpool(uploads.validate, kind, tmp_path, clean_name)
        key = f"uploads/{kind}/{uuid.uuid4().hex}.{validated.ext}"
        ref = await run_in_threadpool(store.put, key, tmp_path, validated.content_type)
    except uploads.UploadError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    except storage.StorageError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    movie, old_ref, warnings = await run_in_threadpool(
        _commit_upload, db, store, movie_id, kind, ref, validated, size, sha256, clean_name, admin.user.id
    )
    # Only after the new asset is live and recorded do we try to remove the one it replaced.
    await run_in_threadpool(release_asset, db, store, old_ref)
    return UploadResult(
        movie=catalog.admin_out(movie, settings),
        asset=UploadedAsset(
            kind=kind, ref=ref, size_bytes=size, content_type=validated.content_type, replaced=bool(old_ref)
        ),
        warnings=warnings,
    )
