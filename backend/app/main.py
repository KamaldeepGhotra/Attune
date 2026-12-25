import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db import Base, add_missing_columns, engine
from app.routers import auth, feed, library, me, playlists, previews

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        add_missing_columns(connection)
    yield


app = FastAPI(title="Attune", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(feed.router)
app.include_router(library.router)
app.include_router(me.router)
app.include_router(playlists.router)
app.include_router(previews.router)


@app.exception_handler(httpx.HTTPError)
def music_service_failed(request: Request, error: httpx.HTTPError) -> JSONResponse:
    """A music service failed in a way no route handled: tell the app, instead of crashing with a bare 500."""
    logger.warning("%s failed: %r", request.url.path, error)
    if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 429:
        return JSONResponse({"detail": "spotify_busy"}, status_code=503)
    return JSONResponse({"detail": "music_service_unavailable"}, status_code=502)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
