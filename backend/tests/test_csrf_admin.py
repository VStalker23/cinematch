import pytest


def test_mutation_without_csrf_token_is_rejected(api, movies):
    api.register()
    api.csrf = None
    r = api.put(f"/api/me/watchlist/{movies[0].id}")
    assert r.status_code == 403
    assert api.get("/api/me/watchlist").json() == []


def test_mutation_with_wrong_csrf_token_is_rejected(api, movies):
    api.register()
    r = api.put(f"/api/me/ratings/{movies[0].id}", json={"value": 5}, headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403


def test_csrf_token_from_another_session_is_rejected(api, make_user, movies):
    api.register("a@example.com")
    other = make_user("b@example.com")
    r = api.put(f"/api/me/watchlist/{movies[0].id}", headers={"X-CSRF-Token": other.csrf})
    assert r.status_code == 403


def test_logout_requires_csrf(api):
    api.register()
    assert api.post("/api/auth/logout", headers={"X-CSRF-Token": "x"}).status_code == 403
    assert api.get("/api/auth/me").status_code == 200


def test_disallowed_origin_is_rejected_for_mutations(api):
    r = api.http.post(
        "/api/auth/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    ok = api.http.post(
        "/api/auth/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert ok.status_code == 401  # reached the handler


def test_cors_is_credentialed_only_for_configured_origin(api):
    good = api.http.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert good.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert good.headers["access-control-allow-credentials"] == "true"
    bad = api.http.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_admin_endpoints_require_admin(api, admin_api):
    assert api.get("/api/admin/movies").status_code == 401
    api.register("plain@example.com")
    assert api.get("/api/admin/movies").status_code == 403
    assert api.post("/api/admin/movies", json={"title": "x"}).status_code == 403
    assert admin_api.get("/api/admin/movies").status_code == 200


def test_admin_mutation_requires_csrf(admin_api):
    r = admin_api.post("/api/admin/movies", json={"title": "X"}, headers={"X-CSRF-Token": "bad"})
    assert r.status_code == 403


def test_admin_create_update_and_plain_text(admin_api):
    r = admin_api.post(
        "/api/admin/movies",
        json={"title": "  <b>Bold</b>\x00 Title ", "synopsis": "<script>alert(1)</script>", "genres": ["Drama", "drama"]},
    )
    assert r.status_code == 201
    movie = r.json()
    assert movie["title"] == "<b>Bold</b> Title"  # stored as plain text, never interpreted
    assert movie["genres"] == ["drama"]
    assert movie["availability"]["playable"] is False
    upd = admin_api.put(f"/api/admin/movies/{movie['id']}", json={"title": "Renamed", "is_active": False})
    assert upd.status_code == 200 and upd.json()["is_active"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"video_ref": "https://untrusted.example/x.mp4", "rights_source": "own"},
        {"video_ref": "http://videos.example.com/x.mp4", "rights_source": "own"},
        {"video_ref": "../secret.mp4", "rights_source": "own"},
        {"video_ref": "C:/secret.mp4", "rights_source": "own"},
        {"video_ref": "demo/x.exe", "rights_source": "own"},
        {"video_ref": "demo/x.mp4"},  # rights source missing
        {"subtitle_ref": "../../etc/passwd.vtt"},
        {"poster_ref": "https://cdn.example/p.png"},
        {"release_year": 1500},
    ],
)
def test_admin_rejects_unsafe_references(admin_api, payload):
    r = admin_api.post("/api/admin/movies", json={"title": "T", **payload})
    assert r.status_code == 422, r.text


def test_admin_accepts_trusted_remote_video(admin_api):
    r = admin_api.post(
        "/api/admin/movies",
        json={"title": "T", "video_ref": "https://videos.example.com/a/b.mp4", "rights_source": "Own work"},
    )
    assert r.status_code == 201
    assert r.json()["availability"] == {
        "playable": True, "kind": "remote", "reason": "Streams from an administrator-approved HTTPS host.",
    }
