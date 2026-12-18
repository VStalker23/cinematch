from sqlalchemy import func, select

from app.models import Rating


def test_rating_validation(api, movies):
    api.register()
    url = f"/api/me/ratings/{movies[0].id}"
    for bad in (0, 6, -1, 4.5, "5", True, None):
        assert api.put(url, json={"value": bad}).status_code == 422, bad
    assert api.put("/api/me/ratings/99999", json={"value": 3}).status_code == 404


def test_one_editable_rating_per_user_and_movie(api, make_user, movies, db_session):
    api.register()
    url = f"/api/me/ratings/{movies[0].id}"
    assert api.put(url, json={"value": 2}).json()["value"] == 2
    assert api.put(url, json={"value": 5}).json()["value"] == 5
    assert db_session.scalar(select(func.count()).select_from(Rating)) == 1
    assert api.get("/api/me/ratings").json() == [{"movie_id": movies[0].id, "value": 5}]
    other = make_user("b@example.com")
    other.put(url, json={"value": 1})
    assert db_session.scalar(select(func.count()).select_from(Rating)) == 2
    assert api.get(f"/api/movies/{movies[0].id}").json()["my_rating"] == 5
    assert api.delete(url).status_code == 204
    assert api.get(f"/api/movies/{movies[0].id}").json()["my_rating"] is None


def test_no_fake_ratings_without_data(api, movies):
    d = api.get(f"/api/movies/{movies[0].id}").json()
    assert d["average_rating"] is None and d["rating_count"] == 0


def test_average_rating_reflects_real_ratings(make_user, movies, api):
    for i, v in enumerate((5, 3)):
        make_user(f"u{i}@example.com").put(f"/api/me/ratings/{movies[0].id}", json={"value": v})
    d = api.get(f"/api/movies/{movies[0].id}").json()
    assert d["average_rating"] == 4.0 and d["rating_count"] == 2


def test_rating_requires_auth(api, movies):
    assert api.put(f"/api/me/ratings/{movies[0].id}", json={"value": 3}).status_code == 401
