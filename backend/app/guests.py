"""Guests: people without a Spotify login (Spotify only lets a few invited people log in), who paste links to public
playlists instead. The playlists become their library, so every feed works as it does for a logged-in user."""

import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.engine import library, store
from app.models import GUEST_PREFIX, LibrarySong, LibrarySync, User, UserSong
from app.spotify.client import get_all_playlist_tracks
from app.dependencies import call_with_fresh_token

MAX_PLAYLISTS = 5
MAX_SONGS = 200  # per playlist: four Spotify requests
KEEP_FOR = timedelta(days=7)

_PLAYLIST_LINK = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?playlist/|spotify:playlist:)([A-Za-z0-9]{22})(?![A-Za-z0-9])")


def playlist_ids(text: str) -> list[str]:
    """The Spotify playlists linked in the text, each once, in order."""
    return list(dict.fromkeys(_PLAYLIST_LINK.findall(text)))


def create(db: Session, ids: list[str]) -> User | None:
    """A new guest whose library is these playlists, or None if they hold no songs."""
    guest = User(spotify_user_id=f"{GUEST_PREFIX}{secrets.token_urlsafe(16)}")
    tracks_by_playlist = {
        playlist_id: [track for track in call_with_fresh_token(guest, db, get_all_playlist_tracks, playlist_id, max_tracks=MAX_SONGS) if track.get("id")]
        for playlist_id in ids
    }
    unique = {track["id"]: track for tracks in tracks_by_playlist.values() for track in tracks}
    if not unique:
        return None
    store.save_songs(db, list(unique.values()))
    db.add(guest)
    db.flush()
    rows = {(track["id"], playlist_id): track.get("added_at") for playlist_id, tracks in tracks_by_playlist.items() for track in tracks}
    db.add_all(
        LibrarySong(user_id=guest.id, spotify_id=spotify_id, source=playlist_id, added_at=datetime.fromisoformat(added) if added else None)
        for (spotify_id, playlist_id), added in rows.items()
    )
    # "running" until the background job has the songs' sound and artist links; the feed can start without them.
    now = datetime.now(timezone.utc)
    db.add(LibrarySync(user_id=guest.id, status="running", songs=len(unique), started_at=now, last_done_at=now))
    db.commit()
    library.start_if_stale(db, guest.id)
    return guest


def _delete(db: Session, user_ids: list[int]) -> None:
    for table in (UserSong, LibrarySong, LibrarySync):
        db.query(table).filter(table.user_id.in_(user_ids)).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
    db.commit()


def delete(db: Session, guest: User) -> None:
    _delete(db, [guest.id])


def delete_old(db: Session) -> None:
    expired = datetime.now(timezone.utc) - KEEP_FOR
    ids = [user_id for (user_id,) in db.query(User.id).filter(User.spotify_user_id.startswith(GUEST_PREFIX), User.connected_at < expired)]
    if ids:
        _delete(db, ids)
