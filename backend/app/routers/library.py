from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.engine import library
from app.models import User

router = APIRouter(prefix="/library", tags=["library"])


@router.get("/status")
def library_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return library.status(db, user.id)
