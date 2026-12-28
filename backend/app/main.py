import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import Base, add_missing_columns, engine
from app.routers import auth, feed, guest, library, me, playlists, previews

logger = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend_dist"  # only in the hosted image, see the root Dockerfile
KNOWN_SECRETS = {"", "dev-secret-change-me", "change-me-to-a-random-string"}


def check_session_secret() -> None:
    """The secret signs logins and encrypts Spotify tokens, so a hosted app must not run with a public one."""
    if settings.hosted and settings.session_secret in KNOWN_SECRETS:
        raise RuntimeError("Set SESSION_SECRET to a long random string")


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_session_secret()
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
app.include_router(guest.router)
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


class _Frontend(StaticFiles):
    def file_response(self, *args, **kwargs):
        # As in frontend/nginx.conf: browsers check for a new version on every visit.
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def serve_frontend(app: FastAPI, directory: Path) -> None:
    """Hosted, the API also serves the built frontend, so login cookies stay on one site."""
    if directory.is_dir():
        app.mount("/", _Frontend(directory=directory, html=True))


serve_frontend(app, FRONTEND_DIR)  # last, so API routes win
