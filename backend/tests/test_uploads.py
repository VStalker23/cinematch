"""Admin uploads: permissions, CSRF, validation, limits, safe replacement, cleanup, local seeking and S3 (mocked)."""

import base64

import pytest
from sqlalchemy import select

from app.models import MediaAsset, Movie

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
VTT = "WEBVTT\n\n00:00.000 --> 00:02.000\nHello\n".encode()


def box(kind: bytes, payload: bytes) -> bytes:
    return (8 + len(payload)).to_bytes(4, "big") + kind + payload


def make_mp4(seconds: int = 12, pad: int = 300_000, moov: bool = True, mdat: bool = True) -> bytes:
    ftyp = box(b"ftyp", b"isom" + (512).to_bytes(4, "big") + b"isomiso2mp41")
    timescale = 1000
    mvhd = box(
        b"mvhd",
        b"\x00\x00\x00\x00" + bytes(8) + timescale.to_bytes(4, "big") + (seconds * timescale).to_bytes(4, "big") + bytes(80),
    )
    body = (bytes(range(256)) * (pad // 256 + 1))[:pad]
    return ftyp + (box(b"moov", mvhd) if moov else b"") + (box(b"mdat", body) if mdat else b"")


def upload(client, movie_id, kind, data, filename, ctype="application/octet-stream", **kw):
    return client.put(
        f"/api/admin/movies/{movie_id}/media/{kind}",
        params={"filename": filename},
        content=data,
        headers={"Content-Type": ctype},
        **kw,
    )


def stored(media_dir, kind):
    folder = media_dir / "uploads" / kind
    return sorted(p.name for p in folder.glob("*")) if folder.exists() else []


def temp_leftovers(media_dir):
    tmp = media_dir / ".tmp"
    return sorted(p.name for p in tmp.glob("*")) if tmp.exists() else []


def row(db_session, movie_id) -> Movie:
    db_session.expire_all()
    return db_session.get(Movie, movie_id)


@pytest.fixture
def movie_id(admin_api):
    r = admin_api.post(
        "/api/admin/movies",
        json={"title": "Upload Test", "synopsis": "A test film.", "rights_source": "Own work, created for tests"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def set_limit(monkeypatch, name, value):
    from app.config import get_settings

    monkeypatch.setenv(name, str(value))
    get_settings.cache_clear()


# ---------- permissions and CSRF ----------
def test_anonymous_cannot_upload(api, movie_id):
    r = upload(api, movie_id, "poster", PNG, "p.png")
    assert r.status_code == 401


def test_customer_cannot_upload_or_read_config(make_user, movie_id, media_dir):
    customer = make_user("customer@example.com")
    assert upload(customer, movie_id, "poster", PNG, "p.png").status_code == 403
    assert customer.get("/api/admin/upload-config").status_code == 403
    assert stored(media_dir, "poster") == []


def test_upload_requires_csrf_token(admin_api, movie_id, media_dir):
    no_header = admin_api.http.put(
        f"/api/admin/movies/{movie_id}/media/poster", params={"filename": "p.png"}, content=PNG
    )
    assert no_header.status_code == 403
    wrong = admin_api.http.put(
        f"/api/admin/movies/{movie_id}/media/poster",
        params={"filename": "p.png"},
        content=PNG,
        headers={"X-CSRF-Token": "not-the-token"},
    )
    assert wrong.status_code == 403
    assert stored(media_dir, "poster") == []


def test_upload_rejects_foreign_origin(admin_api, movie_id):
    r = admin_api.put(
        f"/api/admin/movies/{movie_id}/media/poster",
        params={"filename": "p.png"},
        content=PNG,
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403


def test_upload_config_lists_limits(admin_api):
    body = admin_api.get("/api/admin/upload-config").json()
    assert body["storage"] == "local"
    limits = {item["kind"]: item for item in body["limits"]}
    assert limits["video"]["extensions"] == [".mp4"]
    assert limits["subtitle"]["max_bytes"] > 0


# ---------- valid uploads ----------
def test_poster_upload_saves_reference_and_metadata(admin_api, movie_id, media_dir, db_session):
    r = upload(admin_api, movie_id, "poster", PNG, "My Poster.PNG", "image/png")
    assert r.status_code == 200, r.text
    ref = r.json()["asset"]["ref"]
    assert ref.startswith("uploads/poster/") and ref.endswith(".png")
    assert r.json()["movie"]["poster_ref"] == ref
    assert (media_dir / ref).read_bytes() == PNG
    assert row(db_session, movie_id).poster_ref == ref

    asset = db_session.scalars(select(MediaAsset)).one()
    assert (asset.kind, asset.storage, asset.ref, asset.size_bytes) == ("poster", "local", ref, len(PNG))
    assert asset.original_filename == "My Poster.PNG" and len(asset.sha256) == 64

    public = admin_api.get(f"/api/movies/{movie_id}/poster")
    assert public.status_code == 200 and public.headers["content-type"] == "image/png"
    assert admin_api.get(f"/api/movies/{movie_id}").json()["poster_path"] == f"/movies/{movie_id}/poster"
    assert temp_leftovers(media_dir) == []


@pytest.mark.parametrize("data,name,ext", [(JPEG, "a.jpeg", ".jpg"), (WEBP, "a.webp", ".webp")])
def test_other_poster_formats(admin_api, movie_id, data, name, ext):
    r = upload(admin_api, movie_id, "poster", data, name)
    assert r.status_code == 200, r.text
    assert r.json()["asset"]["ref"].endswith(ext)


def test_subtitle_upload(admin_api, movie_id, media_dir):
    r = upload(admin_api, movie_id, "subtitle", VTT, "captions.vtt", "text/vtt")
    assert r.status_code == 200, r.text
    detail = admin_api.get(f"/api/movies/{movie_id}").json()
    assert detail["subtitle_path"] == f"/movies/{movie_id}/subtitles"
    served = admin_api.get(detail["subtitle_path"].replace("/movies", "/api/movies"))
    assert served.status_code == 200 and served.headers["content-type"].startswith("text/vtt")
    assert served.content == VTT


def test_video_upload_then_seeking_works(admin_api, movie_id, media_dir):
    video = make_mp4(seconds=12)
    r = upload(admin_api, movie_id, "video", video, "film.mp4", "video/mp4")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["movie"]["duration_seconds"] == 12.0  # read from the MP4's own header
    assert body["movie"]["availability"]["playable"] is True
    assert body["warnings"] == []

    url = f"/api/movies/{movie_id}/video"
    head = admin_api.get(url, headers={"Range": "bytes=0-99"})
    assert head.status_code == 206 and len(head.content) == 100
    total = int(head.headers["content-range"].split("/")[1])
    assert total == len(video)

    seek = admin_api.get(url, headers={"Range": "bytes=150000-150999"})
    assert seek.status_code == 206
    assert seek.headers["content-range"] == f"bytes 150000-150999/{total}"
    assert seek.content == video[150000:151000]
    assert seek.headers["content-type"] == "video/mp4" and seek.headers["accept-ranges"] == "bytes"

    tail = admin_api.get(url, headers={"Range": "bytes=-500"})
    assert tail.status_code == 206 and tail.content == video[-500:]
    assert admin_api.get(url, headers={"Range": f"bytes={total + 10}-"}).status_code == 416


def test_viewing_progress_still_works_for_uploaded_video(admin_api, movie_id):
    upload(admin_api, movie_id, "video", make_mp4(seconds=12), "film.mp4")
    r = admin_api.put(f"/api/me/progress/{movie_id}", json={"position_seconds": 5, "ended": False})
    assert r.status_code == 200, r.text
    assert r.json()["duration_seconds"] == 12.0


def test_client_filename_cannot_escape_storage(admin_api, movie_id, media_dir, db_session):
    r = upload(admin_api, movie_id, "poster", PNG, "../../evil.png")
    assert r.status_code == 200, r.text
    ref = r.json()["asset"]["ref"]
    assert ref.startswith("uploads/poster/") and ".." not in ref
    assert (media_dir / ref).is_file()
    assert not (media_dir.parent / "evil.png").exists()
    assert db_session.scalars(select(MediaAsset)).one().original_filename == "evil.png"
    assert upload(admin_api, movie_id, "poster", PNG, "..\\..\\evil.png").status_code == 200


# ---------- invalid uploads ----------
@pytest.mark.parametrize(
    "kind,data,name,message",
    [
        ("poster", b"just some text", "p.png", "not a valid PNG"),
        ("poster", PNG, "p.jpg", "does not match"),
        ("poster", PNG, "p.gif", "must end with"),
        ("poster", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "p.svg", "must end with"),
        ("poster", b"", "p.png", "empty"),
        ("video", b"not a video at all", "v.mp4", "mp4"),
        ("video", make_mp4(), "v.mov", "must end with"),
        ("video", make_mp4(moov=False), "v.mp4", "moov"),
        ("video", make_mp4(mdat=False), "v.mp4", "media data"),
        ("video", make_mp4()[:-1000], "v.mp4", "truncated"),
        ("video", box(b"ftyp", b"heic" + bytes(8)) + box(b"moov", b"") + box(b"mdat", b"x"), "v.mp4", "brand"),
        ("subtitle", b"1\n00:00:01,000 --> 00:00:02,000\nSRT, not VTT\n", "s.vtt", "WEBVTT"),
        ("subtitle", b"WEBVTT\n\n\xff\xfe\xfa", "s.vtt", "UTF-8"),
        ("subtitle", VTT, "s.srt", "must end with"),
    ],
)
def test_invalid_files_are_rejected_without_side_effects(admin_api, movie_id, media_dir, db_session, kind, data, name, message):
    r = upload(admin_api, movie_id, kind, data, name)
    assert r.status_code == 422, r.text
    assert message.lower() in r.json()["detail"].lower()
    assert stored(media_dir, kind) == [] and temp_leftovers(media_dir) == []
    assert db_session.scalars(select(MediaAsset)).all() == []
    assert getattr(row(db_session, movie_id), f"{kind}_ref") is None


def test_invalid_kind_and_missing_movie(admin_api, movie_id):
    assert upload(admin_api, movie_id, "audio", b"x", "a.mp3").status_code == 422
    assert upload(admin_api, 9999, "poster", PNG, "p.png").status_code == 404


def test_rights_information_is_required(admin_api, media_dir):
    r = admin_api.post("/api/admin/movies", json={"title": "No Rights", "rights_source": "  "})
    movie = r.json()["id"]
    res = upload(admin_api, movie, "poster", PNG, "p.png")
    assert res.status_code == 422 and "rights" in res.json()["detail"].lower()
    assert stored(media_dir, "poster") == []


# ---------- size limits ----------
def test_oversized_upload_rejected_by_content_length(admin_api, movie_id, media_dir, monkeypatch):
    set_limit(monkeypatch, "MAX_POSTER_BYTES", 500)
    r = upload(admin_api, movie_id, "poster", PNG + bytes(2000), "p.png")
    assert r.status_code == 413 and "limit" in r.json()["detail"]
    assert stored(media_dir, "poster") == [] and temp_leftovers(media_dir) == []


def test_oversized_streamed_upload_is_cut_off_while_reading(admin_api, movie_id, media_dir, monkeypatch, db_session):
    set_limit(monkeypatch, "MAX_VIDEO_BYTES", 10_000)

    def chunks():  # no Content-Length: the server must count bytes as they arrive
        yield make_mp4(pad=1000)[:500]
        for _ in range(50):
            yield bytes(1000)

    r = upload(admin_api, movie_id, "video", chunks(), "v.mp4")
    assert r.status_code == 413, r.text
    assert stored(media_dir, "video") == [] and temp_leftovers(media_dir) == []
    assert db_session.scalars(select(MediaAsset)).all() == []


def test_limit_is_per_media_type(admin_api, movie_id, monkeypatch):
    set_limit(monkeypatch, "MAX_POSTER_BYTES", 10)
    assert upload(admin_api, movie_id, "poster", PNG, "p.png").status_code == 413
    assert upload(admin_api, movie_id, "subtitle", VTT, "s.vtt").status_code == 200


# ---------- replacement and cleanup ----------
def test_replacing_poster_keeps_new_and_removes_old(admin_api, movie_id, media_dir, db_session):
    first = upload(admin_api, movie_id, "poster", PNG, "a.png").json()["asset"]
    second = upload(admin_api, movie_id, "poster", JPEG, "b.jpg")
    assert second.status_code == 200 and second.json()["asset"]["replaced"] is True
    new_ref = second.json()["asset"]["ref"]
    assert new_ref != first["ref"]
    assert not (media_dir / first["ref"]).exists() and (media_dir / new_ref).exists()
    assert [a.ref for a in db_session.scalars(select(MediaAsset))] == [new_ref]
    assert row(db_session, movie_id).poster_ref == new_ref


def test_failed_replacement_keeps_current_asset(admin_api, movie_id, media_dir, db_session):
    first = upload(admin_api, movie_id, "poster", PNG, "a.png").json()["asset"]["ref"]
    bad = upload(admin_api, movie_id, "poster", b"not an image", "b.png")
    assert bad.status_code == 422
    assert row(db_session, movie_id).poster_ref == first
    assert (media_dir / first).read_bytes() == PNG
    assert stored(media_dir, "poster") == [first.split("/")[-1]] and temp_leftovers(media_dir) == []


def test_storage_failure_keeps_current_asset(admin_api, movie_id, media_dir, db_session, monkeypatch):
    from app.services import storage

    first = upload(admin_api, movie_id, "poster", PNG, "a.png").json()["asset"]["ref"]

    def boom(self, key, source, content_type):
        raise storage.StorageError("disk full")

    monkeypatch.setattr(storage.LocalStorage, "put", boom)
    r = upload(admin_api, movie_id, "poster", JPEG, "b.jpg")
    assert r.status_code == 502 and "disk full" in r.json()["detail"]
    assert row(db_session, movie_id).poster_ref == first
    assert (media_dir / first).exists() and temp_leftovers(media_dir) == []


def test_database_failure_removes_new_file_and_keeps_old(admin_api, movie_id, media_dir, db_session, monkeypatch):
    from app.routers import admin as admin_router

    first = upload(admin_api, movie_id, "poster", PNG, "a.png").json()["asset"]["ref"]

    def broken_asset(**kwargs):
        raise RuntimeError("database exploded")

    monkeypatch.setattr(admin_router, "MediaAsset", broken_asset)
    with pytest.raises(RuntimeError):
        upload(admin_api, movie_id, "poster", JPEG, "b.jpg")
    monkeypatch.undo()

    assert row(db_session, movie_id).poster_ref == first
    assert stored(media_dir, "poster") == [first.split("/")[-1]]
    assert temp_leftovers(media_dir) == []


def test_asset_still_used_by_another_movie_is_not_deleted(admin_api, movie_id, media_dir, db_session):
    shared = upload(admin_api, movie_id, "poster", PNG, "a.png").json()["asset"]["ref"]
    other = admin_api.post("/api/admin/movies", json={"title": "Other", "poster_ref": shared, "rights_source": "Own work for tests"}).json()["id"]

    r = upload(admin_api, movie_id, "poster", JPEG, "b.jpg")
    assert r.status_code == 200
    assert (media_dir / shared).exists()
    assert row(db_session, other).poster_ref == shared
    assert shared in [a.ref for a in db_session.scalars(select(MediaAsset))]

    # once the last reference is replaced, the file is cleaned up
    upload(admin_api, other, "poster", WEBP, "c.webp")
    assert not (media_dir / shared).exists()


def test_hand_placed_media_is_never_deleted(admin_api, movie_id, media_dir):
    (media_dir / "demo").mkdir()
    manual = media_dir / "demo" / "mine.png"
    manual.write_bytes(PNG)
    movie = admin_api.get("/api/admin/movies").json()[0]
    admin_api.put(f"/api/admin/movies/{movie_id}", json={**movie, "poster_ref": "demo/mine.png"})
    assert upload(admin_api, movie_id, "poster", JPEG, "b.jpg").status_code == 200
    assert manual.exists()


def test_object_storage_refs_cannot_be_forged_through_metadata(admin_api, movie_id):
    forged = "s3:uploads/poster/" + "a" * 32 + ".png"
    assert admin_api.post("/api/admin/movies", json={"title": "Forged", "poster_ref": forged}).status_code == 422
    movie = admin_api.get("/api/admin/movies").json()[0]
    assert admin_api.put(f"/api/admin/movies/{movie_id}", json={**movie, "poster_ref": forged}).status_code == 422
    for bad in ("s3:../../etc/passwd", "s3:uploads/video/" + "a" * 32 + ".png"):
        assert admin_api.put(f"/api/admin/movies/{movie_id}", json={**movie, "poster_ref": bad}).status_code == 422


# ---------- S3-compatible storage (mocked with moto; no real cloud service involved) ----------
@pytest.fixture
def s3(monkeypatch):
    import boto3
    from moto import mock_aws

    from app.config import get_settings
    from app.services import storage

    for key, value in {
        "STORAGE_BACKEND": "s3", "S3_BUCKET": "cinematch-test", "S3_REGION": "us-east-1",
        "S3_ACCESS_KEY_ID": "test-access-key", "S3_SECRET_ACCESS_KEY": "test-secret-value-123",
        "S3_PUBLIC_BASE_URL": "",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    storage._cache.clear()
    with mock_aws():
        client = boto3.client(
            "s3", region_name="us-east-1", aws_access_key_id="test-access-key", aws_secret_access_key="test-secret-value-123"
        )
        client.create_bucket(Bucket="cinematch-test")
        yield client
    storage._cache.clear()


def keys(client):
    return sorted(o["Key"] for o in client.list_objects_v2(Bucket="cinematch-test").get("Contents", []))


def test_s3_upload_replace_and_urls(admin_api, movie_id, s3, media_dir, db_session):
    poster = upload(admin_api, movie_id, "poster", PNG, "p.png")
    video = upload(admin_api, movie_id, "video", make_mp4(), "v.mp4")
    assert poster.status_code == 200 and video.status_code == 200, (poster.text, video.text)
    p_ref, v_ref = poster.json()["asset"]["ref"], video.json()["asset"]["ref"]
    assert p_ref.startswith("s3:uploads/poster/") and v_ref.startswith("s3:uploads/video/")
    assert keys(s3) == sorted([p_ref[3:], v_ref[3:]])
    assert s3.head_object(Bucket="cinematch-test", Key=v_ref[3:])["ContentType"] == "video/mp4"
    assert stored(media_dir, "video") == [] and temp_leftovers(media_dir) == []

    detail = admin_api.get(f"/api/movies/{movie_id}").json()
    assert detail["availability"] == {"playable": True, "reason": "Streams from the configured object storage.", "kind": "object"}
    assert detail["video_url"].startswith("https://") and "cinematch-test" in detail["video_url"]
    assert "X-Amz-Signature" in detail["video_url"] and detail["video_path"] is None
    assert "X-Amz-Signature" in detail["poster_url"] and detail["poster_path"] is None
    assert "test-secret-value-123" not in admin_api.get(f"/api/movies/{movie_id}").text
    assert admin_api.get(f"/api/movies/{movie_id}/video").status_code == 404  # backend never proxies object storage

    again = upload(admin_api, movie_id, "poster", JPEG, "q.jpg")
    assert again.status_code == 200
    assert keys(s3) == sorted([again.json()["asset"]["ref"][3:], v_ref[3:]])


def test_s3_public_base_url(admin_api, movie_id, s3, monkeypatch):
    from app.config import get_settings
    from app.services import storage

    monkeypatch.setenv("S3_PUBLIC_BASE_URL", "https://cdn.example.com/media/")
    get_settings.cache_clear()
    storage._cache.clear()
    ref = upload(admin_api, movie_id, "poster", PNG, "p.png").json()["asset"]["ref"]
    assert admin_api.get(f"/api/movies/{movie_id}").json()["poster_url"] == f"https://cdn.example.com/media/{ref[3:]}"


def test_s3_failure_keeps_database_unchanged(admin_api, movie_id, s3, db_session):
    s3.delete_bucket(Bucket="cinematch-test")
    r = upload(admin_api, movie_id, "poster", PNG, "p.png")
    assert r.status_code == 502
    assert row(db_session, movie_id).poster_ref is None
    assert db_session.scalars(select(MediaAsset)).all() == []


def test_s3_video_unavailable_when_backend_not_configured(admin_api, movie_id, s3, monkeypatch):
    from app.config import get_settings

    upload(admin_api, movie_id, "video", make_mp4(), "v.mp4")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    get_settings.cache_clear()
    availability = admin_api.get(f"/api/movies/{movie_id}").json()["availability"]
    assert availability["playable"] is False and "not configured" in availability["reason"]
