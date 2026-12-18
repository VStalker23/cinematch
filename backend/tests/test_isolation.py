def test_watchlist_ratings_progress_are_isolated_between_users(make_user, movies):
    a = make_user("a@example.com")
    b = make_user("b@example.com")
    m = movies[0].id

    a.put(f"/api/me/watchlist/{m}")
    a.put(f"/api/me/ratings/{m}", json={"value": 5})
    a.put(f"/api/me/progress/{m}", json={"position_seconds": 42, "duration_seconds": 100})

    assert b.get("/api/me/watchlist").json() == []
    assert b.get("/api/me/ratings").json() == []
    assert b.get(f"/api/me/progress/{m}").json() is None
    assert b.get("/api/me/continue-watching").json() == []
    detail = b.get(f"/api/movies/{m}").json()
    assert detail["my_rating"] is None and detail["in_watchlist"] is False and detail["progress"] is None

    # B's deletes only affect B's own rows.
    b.delete(f"/api/me/watchlist/{m}")
    b.delete(f"/api/me/ratings/{m}")
    assert len(a.get("/api/me/watchlist").json()) == 1
    assert a.get("/api/me/ratings").json()[0]["value"] == 5
    assert a.get(f"/api/me/progress/{m}").json()["position_seconds"] == 42


def test_user_endpoints_require_authentication(api, movies):
    for path in ("/api/me/watchlist", "/api/me/ratings", "/api/me/continue-watching", f"/api/me/progress/{movies[0].id}"):
        assert api.get(path).status_code == 401


def test_watchlist_add_is_idempotent_and_removable(make_user, movies):
    a = make_user("a@example.com")
    for _ in range(2):
        assert a.put(f"/api/me/watchlist/{movies[0].id}").status_code == 204
    assert [m["id"] for m in a.get("/api/me/watchlist").json()] == [movies[0].id]
    a.delete(f"/api/me/watchlist/{movies[0].id}")
    assert a.get("/api/me/watchlist").json() == []
    assert a.put("/api/me/watchlist/9999").status_code == 404
