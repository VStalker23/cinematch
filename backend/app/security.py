import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import AuthSession, User

# pwdlib's recommended hasher is Argon2id.
_hasher = PasswordHash.recommended()
_DUMMY_HASH = _hasher.hash("cinematch-timing-equalizer")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Always performs a hash verification so unknown emails cost the same time."""
    try:
        return _hasher.verify(password, password_hash or _DUMMY_HASH) and password_hash is not None
    except Exception:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def create_session(db: Session, user: User, settings: Settings) -> tuple[str, AuthSession]:
    db.execute(delete(AuthSession).where(AuthSession.expires_at < _now()))
    token = secrets.token_urlsafe(32)
    session = AuthSession(
        token_hash=_hash_token(token),
        user_id=user.id,
        csrf_token=secrets.token_urlsafe(32),
        expires_at=_now() + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.commit()
    return token, session


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
    )


def load_session(request: Request, db: Session, settings: Settings) -> AuthSession | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if session is None:
        return None
    if session.expires_at <= _now():
        db.delete(session)
        db.commit()
        return None
    return session


class AuthContext:
    def __init__(self, user: User, session: AuthSession):
        self.user = user
        self.session = session


def optional_auth(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthContext | None:
    session = load_session(request, db, settings)
    if session is None:
        return None
    user = db.get(User, session.user_id)
    return AuthContext(user, session) if user else None


def require_auth(ctx: Annotated[AuthContext | None, Depends(optional_auth)]) -> AuthContext:
    if ctx is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    return ctx


def require_csrf(
    request: Request, ctx: Annotated[AuthContext, Depends(require_auth)]
) -> AuthContext:
    """Authenticated endpoint. Unsafe methods must carry the session-bound CSRF token."""
    if request.method in UNSAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not sent or not hmac.compare_digest(sent, ctx.session.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token")
    return ctx


def require_admin(ctx: Annotated[AuthContext, Depends(require_csrf)]) -> AuthContext:
    if not ctx.user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")
    return ctx


CurrentUser = Annotated[AuthContext, Depends(require_csrf)]
AdminUser = Annotated[AuthContext, Depends(require_admin)]
OptionalUser = Annotated[AuthContext | None, Depends(optional_auth)]
