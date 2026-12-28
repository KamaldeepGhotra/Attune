import httpx
from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.sessions import SESSION_COOKIE_NAME, read_session_token
from app.spotify.oauth import app_token, refresh_access_token


def get_current_user(
    db: Session = Depends(get_db),
    attune_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> User:
    if attune_session is None:
        raise HTTPException(status_code=401, detail="Not logged in")

    spotify_user_id = read_session_token(attune_session)
    if spotify_user_id is None:
        raise HTTPException(status_code=401, detail="Invalid session")

    user = db.query(User).filter_by(spotify_user_id=spotify_user_id).one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def raise_if_spotify_session_expired(error: httpx.HTTPStatusError) -> None:
    if error.response.status_code == 401:
        raise HTTPException(status_code=401, detail="Spotify session expired") from error


def refresh_user_token(user: User, db: Session) -> None:
    """Swap an expired Spotify access token for a new one and save it."""
    try:
        tokens = refresh_access_token(user.refresh_token)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 429 or error.response.status_code >= 500:
            raise  # Spotify is having trouble; the user is still logged in
        raise HTTPException(status_code=401, detail="Spotify session expired") from error

    user.access_token = tokens["access_token"]
    user.refresh_token = tokens.get("refresh_token") or user.refresh_token
    db.commit()


def get_spotify_user(user: User = Depends(get_current_user)) -> User:
    """The current user, for actions that change their Spotify account, which guests don't have."""
    if user.is_guest:
        raise HTTPException(status_code=403, detail="guest")
    return user


def _call_as_app(spotify_call, *args, **kwargs):
    token = app_token()
    try:
        return spotify_call(token, *args, **kwargs)
    except httpx.HTTPStatusError as error:
        if error.response.status_code != 401:
            raise
    return spotify_call(app_token(rejected=token), *args, **kwargs)


def call_with_fresh_token(user: User, db: Session, spotify_call, *args, **kwargs):
    if user.is_guest:
        return _call_as_app(spotify_call, *args, **kwargs)
    try:
        return spotify_call(user.access_token, *args, **kwargs)
    except httpx.HTTPStatusError as error:
        if error.response.status_code != 401:
            raise

    refresh_user_token(user, db)

    try:
        return spotify_call(user.access_token, *args, **kwargs)
    except httpx.HTTPStatusError as error:
        raise_if_spotify_session_expired(error)
        raise
