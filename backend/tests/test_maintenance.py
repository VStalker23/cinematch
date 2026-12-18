from sqlalchemy import select

from app.cli import main
from app.models import Movie, Rating, WatchlistItem, WatchProgress
from app.seed import DEMO_MOVIES, SOURCE
from app.services import recommender


def legacy_movie(index=0):
    key, title, year, genres, synopsis = DEMO_MOVIES[index]
    return Movie(
        seed_key=key, title=title, release_year=year, genres=genres, synopsis=synopsis,
        language="en", video_ref=f"demo/{key}.mp4", rights_source=SOURCE, is_active=True,
    )


def run_command(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["app.cli", "archive-fictional-seeds", *args])
    assert main() == 0


def test_dry_run_and_apply_preserve_users_and_filter_public_catalog(db_session, api, make_user, monkeypatch, capsys):
    old = legacy_movie()
    real = Movie(title="Big Buck Bunny", synopsis="A film", genres=["drama"])
    db_session.add_all([old, real, Movie(title="Sintel"), Movie(title="Administrator added")])
    db_session.commit()
    user = make_user("viewer@example.com")
    assert user.put(f"/api/me/ratings/{old.id}", json={"value": 5}).status_code == 200
    assert user.put(f"/api/me/watchlist/{old.id}").status_code == 204
    assert user.put(f"/api/me/progress/{old.id}", json={"position_seconds": 4, "ended": False}).status_code == 200
    recommender.get_index(db_session)

    run_command(monkeypatch)
    assert "WOULD ARCHIVE" in capsys.readouterr().out
    db_session.refresh(old)
    assert old.is_active

    run_command(monkeypatch, "--apply")
    assert "ARCHIVE" in capsys.readouterr().out
    db_session.refresh(old)
    assert not old.is_active
    assert db_session.scalar(select(Rating).where(Rating.movie_id == old.id))
    assert db_session.scalar(select(WatchlistItem).where(WatchlistItem.movie_id == old.id))
    assert db_session.scalar(select(WatchProgress).where(WatchProgress.movie_id == old.id))
    assert api.get(f"/api/movies/{old.id}").status_code == 404
    assert old.id not in [m["id"] for m in api.get("/api/movies").json()["items"]]
    assert old.id not in [r["movie"]["id"] for r in api.get("/api/recommendations").json()["items"]]
    assert old.id not in [r["movie"]["id"] for r in api.get(f"/api/movies/{real.id}/similar").json()]
    assert {m["title"] for m in api.get("/api/movies").json()["items"]} == {
        "Big Buck Bunny", "Sintel", "Administrator added",
    }


def test_modified_unknown_and_media_backed_entries_are_skipped(db_session, media_dir, monkeypatch, capsys):
    changed = legacy_movie(0)
    changed.title = "Edited by administrator"
    media = legacy_movie(1)
    touched = legacy_movie(2)
    unknown = Movie(seed_key="other-identifier", title="Another movie")
    db_session.add_all([changed, media, touched, unknown])
    db_session.commit()
    touched.synopsis = "Temporarily edited"
    db_session.commit()
    touched.synopsis = DEMO_MOVIES[2][4]
    db_session.commit()
    directory = media_dir / "demo"
    directory.mkdir()
    video = directory / f"{media.seed_key}.mp4"
    video.write_bytes(b"existing media")

    run_command(monkeypatch, "--apply")
    output = capsys.readouterr().out
    assert "modified fields: title" in output
    assert "referenced media exists" in output
    assert "record has been updated" in output
    assert "unknown seed identifier" in output
    db_session.expire_all()
    assert all(db_session.get(Movie, m.id).is_active for m in [changed, media, touched, unknown])
    assert video.read_bytes() == b"existing media"


def test_unavailable_media_root_skips_entries(db_session, media_dir, monkeypatch, capsys):
    movie = legacy_movie()
    db_session.add(movie)
    db_session.commit()
    monkeypatch.setenv("MEDIA_ROOT", str(media_dir / "unavailable"))
    from app.config import get_settings
    get_settings.cache_clear()
    run_command(monkeypatch, "--apply")
    assert "media directory unavailable" in capsys.readouterr().out
    db_session.refresh(movie)
    assert movie.is_active


def test_ambiguous_media_directory_skips_entries(db_session, media_dir, monkeypatch, capsys):
    movie = legacy_movie()
    db_session.add(movie)
    db_session.commit()
    (media_dir / "demo").write_text("not a directory")
    run_command(monkeypatch, "--apply")
    assert "referenced media directory is not a regular directory" in capsys.readouterr().out
    db_session.refresh(movie)
    assert movie.is_active
