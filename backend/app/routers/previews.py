from fastapi import APIRouter, Depends

from app.dependencies import get_current_user
from app.previews import find_preview_url

router = APIRouter(prefix="/previews", tags=["previews"])


@router.get("", dependencies=[Depends(get_current_user)])
def get_preview(title: str, artist: str, isrc: str | None = None) -> dict:
    return {"url": find_preview_url(isrc, title, artist)}
