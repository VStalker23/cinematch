from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.models import AuthSession, User


def test_register_login_me_logout_flow(api, db_session):
    r = api.register("a@example.com")
    body = r.json()
    assert body["user"]["email"] == "a@example.com"
    assert body["user"]["is_admin"] is False
    assert "password" not in r.text and "hash" not in r.text

    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=" in cookie

    assert api.get("/api/auth/me").status_code == 200
    assert api.post("/api/auth/logout").status_code == 204
    assert api.get("/api/auth/me").status_code == 401  # cookie was cleared and session deleted
    assert db_session.scalar(select(AuthSession.id)) is None


def test_password_and_session_token_are_not_stored_in_plaintext(api, db_session):
    r = api.register("a@example.com", password="s3cret-passphrase")
    user = db_session.scalar(select(User))
    assert user.password_hash.startswith("$argon2")
    assert "s3cret" not in user.password_hash
    token = api.http.cookies.get("cinematch_session")
    assert token and db_session.scalar(select(AuthSession.token_hash)) != token


def test_registration_cannot_grant_admin(api, db_session):
    r = api.http.post(
        "/api/auth/register",
        json={"email": "evil@example.com", "password": "correct-horse-battery", "display_name": "x", "is_admin": True},
    )
    assert r.status_code == 201 and r.json()["user"]["is_admin"] is False
    assert db_session.scalar(select(User.is_admin)) is False


def test_duplicate_email_and_weak_password(api):
    api.register("a@example.com")
    other = type(api)()
    dup = other.http.post(
        "/api/auth/register",
        json={"email": "A@Example.com", "password": "correct-horse-battery", "display_name": "dup"},
    )
    assert dup.status_code == 409
    weak = other.http.post(
        "/api/auth/register", json={"email": "b@example.com", "password": "short", "display_name": "b"}
    )
    assert weak.status_code == 422


def test_login_errors_are_generic(api):
    api.register("a@example.com")
    other = type(api)()
    assert other.login("a@example.com", "wrong-password!!").status_code == 401
    assert other.login("nobody@example.com", "wrong-password!!").status_code == 401
    assert other.login("a@example.com", "correct-horse-battery").status_code == 200


def test_expired_session_is_rejected_and_removed(api, db_session):
    api.register("a@example.com")
    db_session.execute(update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db_session.commit()
    assert api.get("/api/auth/me").status_code == 401
    assert db_session.scalar(select(AuthSession.id)) is None


def test_tampered_cookie_is_rejected(api):
    api.register("a@example.com")
    api.http.cookies.clear()
    api.http.cookies.set("cinematch_session", "not-a-real-token")
    assert api.get("/api/auth/me").status_code == 401
