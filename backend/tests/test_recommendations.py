from sqlalchemy import update

from app.models import Movie, User
from app.services import recommender


def rec(api):
    return api.get("/api/recommendations").json()


def test_anonymous_gets_clearly_non_personalized_editorial(api, movies):
    r = rec(api)
    assert r["personalized"] is False and r["mode"] == "editorial"
    assert "not personalized" in r["label"].lower()
    assert len(r["items"]) == len(movies)


def test_user_without_preferences_sees_popular_from_real_ratings(make_user, movies):
    other = make_user("o@example.com")
    other.put(f"/api/me/ratings/{movies[2].id}", json={"value": 5})
    newbie = make_user("n@example.com")
    r = rec(newbie)
    assert r["mode"] == "popular" and r["personalized"] is False
    assert [i["movie"]["id"] for i in r["items"]] == [movies[2].id]
    assert "Rated by 1 member" in r["items"][0]["reasons"][0]


def test_cold_start_uses_selected_favorite_genres(make_user, movies):
    u = make_user("u@example.com")
    assert u.put("/api/auth/preferences", json={"favorite_genres": ["Romance"]}).status_code == 200
    r = rec(u)
    assert r["mode"] == "personalized_genres" and r["personalized"] is True
    assert [i["movie"]["id"] for i in r["items"]] == [movies[2].id]
    assert r["items"][0]["reasons"] == ["Matches your favorite genres: romance"]


def test_ratings_drive_recommendations_and_exclude_rated(make_user, movies):
    u = make_user("u@example.com")
    u.put(f"/api/me/ratings/{movies[0].id}", json={"value": 5})  # Space Garden (liked)
    u.put(f"/api/me/ratings/{movies[3].id}", json={"value": 1})  # disliked, must still be excluded
    r = rec(u)
    ids = [i["movie"]["id"] for i in r["items"]]
    assert r["mode"] == "personalized_ratings" and r["personalized"] is True
    assert movies[0].id not in ids and movies[3].id not in ids
    assert ids[0] == movies[1].id  # Star Harvest: same genre + space station theme
    reasons = " ".join(r["items"][0]["reasons"])
    assert "Because you rated Space Garden 5/5" in reasons
    assert "sci-fi" in reasons


def test_low_ratings_alone_do_not_create_a_profile(make_user, movies):
    u = make_user("u@example.com")
    u.put(f"/api/me/ratings/{movies[0].id}", json={"value": 2})
    r = rec(u)
    assert r["personalized"] is False
    assert movies[0].id not in [i["movie"]["id"] for i in r["items"]]


def test_similar_movies_endpoint_explains_itself(api, movies):
    items = api.get(f"/api/movies/{movies[0].id}/similar").json()
    assert items and items[0]["movie"]["id"] == movies[1].id
    assert movies[0].id not in [i["movie"]["id"] for i in items]
    assert any("Shared genres: sci-fi" in reason for reason in items[0]["reasons"])


def test_sparse_and_empty_metadata_do_not_break(api, db_session):
    db_session.add_all([Movie(title="Untitled A", synopsis="", genres=[]), Movie(title="Untitled B", synopsis="", genres=[])])
    db_session.commit()
    mid = db_session.query(Movie.id).first()[0]
    assert api.get(f"/api/movies/{mid}/similar").json() == []
    assert rec(api)["mode"] == "editorial"


def test_only_stop_words_metadata_is_handled(api, db_session):
    db_session.add(Movie(title="The", synopsis="the and of", genres=[]))
    db_session.commit()
    mid = db_session.query(Movie.id).first()[0]
    assert api.get(f"/api/movies/{mid}/similar").json() == []


def test_index_is_cached_and_refreshed_when_catalog_changes(db_session, movies, admin_api):
    first = recommender.get_index(db_session)
    assert recommender.get_index(db_session) is first  # cached, no rebuild

    r = admin_api.put(
        f"/api/admin/movies/{movies[4].id}",
        json={"title": "Quiet Kitchen", "synopsis": "Two translators fall in love through letters across a lantern festival.", "genres": ["romance"]},
    )
    assert r.status_code == 200
    second = recommender.get_index(db_session)
    assert second is not first and second.fingerprint != first.fingerprint
    after = recommender.similar_movies(second, movies[4].id)
    assert after[0][0] == movies[2].id  # now most similar to Love Letters


def test_direct_db_changes_also_refresh_index(db_session, movies):
    first = recommender.get_index(db_session)
    db_session.execute(update(Movie).where(Movie.id == movies[0].id).values(synopsis="Completely different words about cooking pasta."))
    db_session.commit()
    assert recommender.get_index(db_session) is not first


def test_deactivated_movies_leave_recommendations(make_user, admin_api, movies):
    u = make_user("u@example.com")
    u.put(f"/api/me/ratings/{movies[0].id}", json={"value": 5})
    admin_api.put(f"/api/admin/movies/{movies[1].id}", json={"title": "Star Harvest", "is_active": False})
    assert movies[1].id not in [i["movie"]["id"] for i in rec(u)["items"]]
