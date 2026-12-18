import pytest

from app.config import get_settings
from app.models import Movie
from app.services import media

PAYLOAD = bytes(range(256)) * 40  # 10,240 bytes


@pytest.fixture
def playable(db_session, media_dir):
    (media_dir / "demo").mkdir()
    (media_dir / "demo" / "clip.mp4").write_bytes(PAYLOAD)
    (media_dir / "demo" / "clip.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nHi\n")
    movie = Movie(title="Clip", video_ref="demo/clip.mp4", subtitle_ref="demo/clip.vtt", rights_source="own")
    db_session.add(movie)
    db_session.commit()
    return movie


def test_full_response_advertises_range_support(api, playable):
    r = api.get(f"/api/movies/{playable.id}/video")
    assert r.status_code == 200
    assert r.headers["content-type"] == "video/mp4"
    assert r.headers["accept-ranges"] == "bytes"
    assert r.content == PAYLOAD
    assert r.headers["x-content-type-options"] == "nosniff"


def test_byte_range_returns_206_with_exact_slice(api, playable):
    r = api.get(f"/api/movies/{playable.id}/video", headers={"Range": "bytes=100-199"})
    assert r.status_code == 206
    assert r.headers["content-range"] == f"bytes 100-199/{len(PAYLOAD)}"
    assert r.headers["content-length"] == "100"
    assert r.content == PAYLOAD[100:200]
    assert r.headers["content-type"] == "video/mp4"


def test_open_ended_and_suffix_ranges(api, playable):
    r = api.get(f"/api/movies/{playable.id}/video", headers={"Range": "bytes=10000-"})
    assert r.status_code == 206 and r.content == PAYLOAD[10000:]
    r = api.get(f"/api/movies/{playable.id}/video", headers={"Range": "bytes=-50"})
    assert r.status_code == 206 and r.content == PAYLOAD[-50:]


def test_unsatisfiable_range_returns_416(api, playable):
    r = api.get(f"/api/movies/{playable.id}/video", headers={"Range": "bytes=999999-"})
    assert r.status_code == 416
    assert r.headers["content-range"] == f"bytes */{len(PAYLOAD)}"


def test_subtitles_served_as_webvtt(api, playable):
    r = api.get(f"/api/movies/{playable.id}/subtitles")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/vtt")
    detail = api.get(f"/api/movies/{playable.id}").json()
    assert detail["subtitle_path"] == f"/movies/{playable.id}/subtitles"
    assert detail["availability"]["playable"] is True
    assert detail["video_path"] == f"/movies/{playable.id}/video"


def test_missing_file_is_reported_unavailable_not_playable(api, db_session):
    db_session.add(Movie(title="Ghost", video_ref="demo/missing.mp4", rights_source="own"))
    db_session.commit()
    mid = db_session.query(Movie.id).first()[0]
    d = api.get(f"/api/movies/{mid}").json()
    assert d["availability"]["playable"] is False and d["video_path"] is None
    assert api.get(f"/api/movies/{mid}/video").status_code == 404


def test_inactive_movie_video_is_not_served(api, playable, db_session):
    playable.is_active = False
    db_session.commit()
    assert api.get(f"/api/movies/{playable.id}/video").status_code == 404


@pytest.mark.parametrize(
    "ref",
    ["../secret.mp4", "demo/../../secret.mp4", "..\\secret.mp4", "/etc/secret.mp4", "C:/secret.mp4", "demo//clip.mp4", "%2e%2e/secret.mp4"],
)
def test_path_traversal_is_blocked_even_if_db_holds_bad_ref(api, db_session, media_dir, ref):
    (media_dir.parent / "secret.mp4").write_bytes(b"top secret")  # outside MEDIA_ROOT
    db_session.add(Movie(title="Evil", video_ref=ref, rights_source="x"))
    db_session.commit()
    mid = db_session.query(Movie.id).first()[0]
    assert api.get(f"/api/movies/{mid}/video").status_code == 404
    assert media.resolve_local(ref, get_settings(), media.VIDEO_EXTENSIONS) is None


def test_nul_byte_reference_is_rejected():
    assert media.resolve_local("demo/clip.mp4\x00.png", get_settings(), media.VIDEO_EXTENSIONS) is None


def test_symlink_escape_is_blocked(db_session, media_dir):
    outside = media_dir.parent / "outside.mp4"
    outside.write_bytes(b"x")
    link = media_dir / "link.mp4"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks not permitted on this system (needs Developer Mode/admin on Windows)")
    assert media.resolve_local("link.mp4", get_settings(), media.VIDEO_EXTENSIONS) is None


def test_wrong_extension_is_not_served(db_session, media_dir):
    (media_dir / "notes.txt").write_text("hi")
    assert media.resolve_local("notes.txt", get_settings(), media.VIDEO_EXTENSIONS) is None


def test_remote_video_requires_trusted_https_origin():
    s = get_settings()
    assert media.is_trusted_remote("https://videos.example.com/a.mp4", s)
    assert not media.is_trusted_remote("https://videos.example.com.evil.io/a.mp4", s)
    assert not media.is_trusted_remote("http://videos.example.com/a.mp4", s)
    assert not media.is_trusted_remote("https://user:pw@videos.example.com/a.mp4", s)
    assert not media.is_trusted_remote("https://videos.example.com/a.html", s)
