import pytest
from fastapi.testclient import TestClient

from app import db as app_db
from app.main import app
from app.services import recommender


def put(api, movie_id, **body):
    return api.put(f"/api/me/progress/{movie_id}", json=body)


def test_progress_save_and_read(make_user, movies):
    a = make_user("a@example.com")
    r = put(a, movies[0].id, position_seconds=30.5, duration_seconds=120)
    assert r.status_code == 200 and r.json()["position_seconds"] == 30.5 and r.json()["completed"] is False
    assert a.get(f"/api/me/progress/{movies[0].id}").json()["duration_seconds"] == 120
    assert a.get(f"/api/movies/{movies[0].id}").json()["progress"]["position_seconds"] == 30.5


@pytest.mark.parametrize("body", [
    {"position_seconds": -1},
    {"position_seconds": 10**9},
    {"position_seconds": "abc"},
    {"position_seconds": 5, "duration_seconds": 0},
    {"position_seconds": 5, "duration_seconds": -3},
    {},
])
def test_invalid_progress_is_rejected(make_user, movies, body):
    assert put(make_user("a@example.com"), movies[0].id, **body).status_code == 422


def test_nan_and_infinity_are_rejected(make_user, movies):
    a = make_user("a@example.com")
    for raw in ('{"position_seconds": NaN}', '{"position_seconds": Infinity}'):
        r = a.http.put(
            f"/api/me/progress/{movies[0].id}", content=raw,
            headers={"X-CSRF-Token": a.csrf, "Content-Type": "application/json"},
        )
        assert r.status_code == 422


def test_position_is_clamped_to_known_duration(make_user, movies):
    a = make_user("a@example.com")
    assert put(a, movies[0].id, position_seconds=500, duration_seconds=100).json()["position_seconds"] == 100


def test_catalog_duration_is_authoritative(make_user, movies, db_session):
    movies[0].duration_seconds = 60
    db_session.commit()
    a = make_user("a@example.com")
    r = put(a, movies[0].id, position_seconds=90, duration_seconds=9999).json()
    assert r["position_seconds"] == 60 and r["duration_seconds"] == 60


def test_completion_and_continue_watching(make_user, movies):
    a = make_user("a@example.com")
    put(a, movies[0].id, position_seconds=40, duration_seconds=100)
    put(a, movies[1].id, position_seconds=2, duration_seconds=100)  # too little to list
    cont = a.get("/api/me/continue-watching").json()
    assert [c["movie"]["id"] for c in cont] == [movies[0].id]

    done = put(a, movies[0].id, position_seconds=96, duration_seconds=100).json()
    assert done["completed"] is True
    assert a.get("/api/me/continue-watching").json() == []

    ended = put(a, movies[2].id, position_seconds=10, ended=True).json()
    assert ended["completed"] is True

    # Rewatching from the start un-completes it.
    assert put(a, movies[0].id, position_seconds=20, duration_seconds=100).json()["completed"] is False


def test_progress_for_inactive_or_missing_movie(make_user, movies, db_session):
    a = make_user("a@example.com")
    assert put(a, 9999, position_seconds=1).status_code == 404
    movies[0].is_active = False
    db_session.commit()
    assert put(a, movies[0].id, position_seconds=10).status_code == 404


def test_progress_survives_backend_restart(make_user, movies, test_db_url):
    a = make_user("a@example.com")
    put(a, movies[0].id, position_seconds=33, duration_seconds=100)
    cookie = a.http.cookies.get("cinematch_session")

    # Simulate a restart: new engine/connection pool, empty in-process caches, brand-new client.
    app_db.init_engine(test_db_url)
    recommender.invalidate_cache()
    fresh = TestClient(app)
    fresh.cookies.set("cinematch_session", cookie)
    assert fresh.get("/api/auth/me").status_code == 200
    assert fresh.get(f"/api/me/progress/{movies[0].id}").json()["position_seconds"] == 33
