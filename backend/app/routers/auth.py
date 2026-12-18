from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import AuthSession, User
from app.schemas import LoginIn, PreferencesIn, RegisterIn, SessionOut, UserOut
from app.security import (
    CurrentUser,
    OptionalUser,
    clear_session_cookie,
    create_session,
    hash_password,
    set_session_cookie,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]


@router.post("/register", response_model=SessionOut, status_code=201)
def register(body: RegisterIn, response: Response, db: DB, settings: Cfg):
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    # is_admin is never read from client input; admins are created only through the CLI.
    user = User(email=email, display_name=body.display_name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    token, session = create_session(db, user, settings)
    set_session_cookie(response, token, settings)
    return SessionOut(user=UserOut.model_validate(user), csrf_token=session.csrf_token)


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, response: Response, db: DB, settings: Cfg):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(body.password, user.password_hash if user else None) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    token, session = create_session(db, user, settings)
    set_session_cookie(response, token, settings)
    return SessionOut(user=UserOut.model_validate(user), csrf_token=session.csrf_token)


@router.post("/logout", status_code=204)
def logout(ctx: CurrentUser, response: Response, db: DB, settings: Cfg):
    db.delete(db.get(AuthSession, ctx.session.id))
    db.commit()
    clear_session_cookie(response, settings)


@router.get("/me", response_model=SessionOut)
def me(ctx: OptionalUser):
    if ctx is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return SessionOut(user=UserOut.model_validate(ctx.user), csrf_token=ctx.session.csrf_token)


@router.put("/preferences", response_model=UserOut)
def set_preferences(body: PreferencesIn, ctx: CurrentUser, db: DB):
    user = db.get(User, ctx.user.id)
    user.favorite_genres = body.favorite_genres
    db.commit()
    return UserOut.model_validate(user)
