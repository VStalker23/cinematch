"""Conservative maintenance for historical fictional catalog entries."""

from pathlib import Path
from stat import S_ISDIR

from sqlalchemy import select

from app.config import get_settings
from app.db import session_factory
from app.models import Movie
from app.seed import DEMO_MOVIES, SOURCE


def _media_reason(root: Path, key: str) -> str | None:
    # A legacy video may have been supplied without any database edit.
    try:
        if not S_ISDIR(root.stat().st_mode):
            return "media directory unavailable"
    except FileNotFoundError:
        return "media directory unavailable"
    except OSError:
        return "cannot inspect media directory"
    directory = root / "demo"
    try:
        mode = directory.lstat().st_mode
    except FileNotFoundError:
        return None
    except OSError:
        return "cannot inspect referenced media directory"
    if not S_ISDIR(mode):
        return "referenced media directory is not a regular directory"
    try:
        (directory / f"{key}.mp4").lstat()
    except FileNotFoundError:
        return None
    except OSError:
        return "cannot inspect referenced media"
    return "referenced media exists"


def archive_fictional_seeds(*, apply: bool = False) -> None:
    definitions = {entry[0]: entry for entry in DEMO_MOVIES}
    print("APPLY: archiving eligible entries" if apply else "DRY RUN: no changes will be made")
    with session_factory()() as db:
        statement = select(Movie).where(Movie.seed_key.is_not(None)).order_by(Movie.id)
        if apply:
            statement = statement.with_for_update()
        movies = db.scalars(statement).all()
        eligible = skipped = 0
        for movie in movies:
            entry = definitions.get(movie.seed_key)
            if entry is None:
                reason = "unknown seed identifier"
            else:
                key, title, year, genres, synopsis = entry
                expected = {
                    "title": title, "release_year": year, "genres": genres, "synopsis": synopsis,
                    "language": "en", "video_ref": f"demo/{key}.mp4", "poster_ref": None,
                    "subtitle_ref": None, "duration_seconds": None, "rights_source": SOURCE,
                }
                changed = [name for name, value in expected.items() if getattr(movie, name) != value]
                if changed:
                    reason = "modified fields: " + ", ".join(changed)
                elif movie.created_at != movie.updated_at:
                    reason = "record has been updated"
                elif not movie.is_active:
                    reason = "already inactive"
                else:
                    reason = _media_reason(get_settings().media_path, key)
            if reason:
                skipped += 1
                print(f"SKIP id={movie.id} key={movie.seed_key} title={movie.title!r}: {reason}")
                continue
            eligible += 1
            print(f"{'ARCHIVE' if apply else 'WOULD ARCHIVE'} id={movie.id} key={movie.seed_key} title={movie.title!r}")
            if apply:
                movie.is_active = False
        if apply:
            db.commit()
        print(f"{eligible} eligible, {skipped} skipped for review; no movies or media deleted.")
