from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import call_with_fresh_token, get_current_user
from app.models import User
from app.spotify.client import get_current_user_profile

router = APIRouter(prefix="/me", tags=["me"])


@router.get("")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if user.is_guest:
        return {"display_name": "Guest", "image_url": None, "guest": True}
    profile = call_with_fresh_token(user, db, get_current_user_profile)

    images = profile.get("images") or []
    return {
        "display_name": profile.get("display_name") or profile["id"],
        "image_url": images[0]["url"] if images else None,
    }
