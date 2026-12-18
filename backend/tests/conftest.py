"""Test harness.

Database integration tests need a PostgreSQL *server* you can create databases on:

* Set TEST_DATABASE_URL to a server URL (e.g. postgresql+psycopg://postgres:pw@localhost:5432/postgres).
  A uniquely named throwaway database is created, migrated with Alembic, and dropped afterwards.
* If TEST_DATABASE_URL is unset and `pgserver` (requirements-dev.txt) is installed, a temporary local
  PostgreSQL is started in a temp directory.
* Otherwise the run FAILS with an explanation. PostgreSQL tests are never silently skipped.

Your development DATABASE_URL is never used: it is overridden before the app is imported.
"""

import os
import tempfile
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

_pg_server = None


def _server_url() -> str:
    global _pg_server
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    try:
        import pgserver
    except ImportError:
        pytest.exit(
            "PostgreSQL is required for tests. Set TEST_DATABASE_URL to a PostgreSQL server URL "
            "(a throwaway database will be created) or `pip install pgserver` (requirements-dev.txt).",
            returncode=2,
        )
    _pg_server = pgserver.get_server(tempfile.mkdtemp(prefix="cinematch-testpg-"), cleanup_mode="stop")
    return _pg_server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)


def pytest_sessionstart(session):
    admin_url = make_url(_server_url())
    db_name = f"cinematch_test_{uuid.uuid4().hex[:10]}"
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    test_url = admin_url.set(database=db_name).render_as_string(hide_password=False)
    session.config._cm = {"admin": admin_engine, "name": db_name, "url": test_url}

    # Must happen before importing the app so no code can pick up the development database.
    os.environ["DATABASE_URL"] = test_url
    os.environ["CORS_ORIGINS"] = "http://localhost:5173"
    os.environ["COOKIE_SECURE"] = "false"

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", test_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def pytest_sessionfinish(session, exitstatus):
    info = getattr(session.config, "_cm", None)
    if not info:
        return
    from app import db

    if db._engine is not None:
        db._engine.dispose()
    with info["admin"].connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{info["name"]}" WITH (FORCE)'))
    info["admin"].dispose()


@pytest.fixture(scope="session")
def test_db_url(request):
    return request.config._cm["url"]


@pytest.fixture(autouse=True)
def clean_db(test_db_url, tmp_path, monkeypatch):
    from app import db
    from app.config import get_settings
    from app.services import recommender

    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path / "media"))
    (tmp_path / "media").mkdir()
    monkeypatch.setenv("TRUSTED_VIDEO_ORIGINS", "https://videos.example.com")
    get_settings.cache_clear()
    db.init_engine(test_db_url)
    with db.get_engine().begin() as conn:
        conn.execute(
            text(
                "TRUNCATE users, sessions, movies, watchlist_items, ratings, watch_progress, media_assets "
                "RESTART IDENTITY CASCADE"
            )
        )
    recommender.invalidate_cache()
    yield
    get_settings.cache_clear()


@pytest.fixture
def media_dir(tmp_path) -> Path:
    return tmp_path / "media"


@pytest.fixture
def db_session():
    from app.db import session_factory

    with session_factory()() as session:
        yield session


class Api:
    """TestClient wrapper that remembers the CSRF token returned at login."""

    def __init__(self):
        from fastapi.testclient import TestClient

        from app.main import app

        self.http = TestClient(app, base_url="http://testserver")
        self.csrf: str | None = None

    def register(self, email="user@example.com", password="correct-horse-battery", name="Test User"):
        r = self.http.post("/api/auth/register", json={"email": email, "password": password, "display_name": name})
        assert r.status_code == 201, r.text
        self.csrf = r.json()["csrf_token"]
        return r

    def login(self, email, password):
        r = self.http.post("/api/auth/login", json={"email": email, "password": password})
        if r.status_code == 200:
            self.csrf = r.json()["csrf_token"]
        return r

    def _h(self, extra):
        headers = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        headers.update(extra or {})
        return headers

    def get(self, url, **kw):
        return self.http.get(url, **kw)

    def post(self, url, headers=None, **kw):
        return self.http.post(url, headers=self._h(headers), **kw)

    def put(self, url, headers=None, **kw):
        return self.http.put(url, headers=self._h(headers), **kw)

    def delete(self, url, headers=None, **kw):
        return self.http.delete(url, headers=self._h(headers), **kw)


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def make_user():
    def _make(email):
        client = Api()
        client.register(email=email)
        return client

    return _make


@pytest.fixture
def admin_api(db_session):
    from sqlalchemy import update

    from app.models import User

    client = Api()
    client.register(email="admin@example.com")
    db_session.execute(update(User).where(User.email == "admin@example.com").values(is_admin=True))
    db_session.commit()
    return client


@pytest.fixture
def movies(db_session):
    """Small catalog with distinct genres/themes, all active."""
    from app.models import Movie

    data = [
        ("Space Garden", "A botanist grows plants on a failing space station orbiting a dying planet.", ["sci-fi", "drama"], 2023),
        ("Star Harvest", "Astronauts farm vegetables on a distant space station while the crew debates returning.", ["sci-fi"], 2022),
        ("Love Letters", "Two translators fall in love through letters written across a festival of lanterns.", ["romance", "drama"], 2019),
        ("Rooftop Chase", "A courier races across rooftops carrying a package every gang wants tonight.", ["action", "thriller"], 2021),
        ("Quiet Kitchen", "Families cook the same recipe and share stories about their grandparents.", ["documentary"], 2020),
    ]
    rows = [Movie(title=t, synopsis=s, genres=g, release_year=y, rights_source="test") for t, s, g, y in data]
    db_session.add_all(rows)
    db_session.commit()
    return rows
