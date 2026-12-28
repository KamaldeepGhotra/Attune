"""Each user's library (Liked Songs and the playlists they own), synced in the background into the database.

It's the core taste signal: feeds never suggest a song the user already has, and rank the rest by how they
sound next to it. A sync reads Spotify one request at a time, at most once a day, and never blocks a feed.
"""

import logging
import math
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.dependencies import call_with_fresh_token
from app.engine import seeds, store
from app.engine.taste import ReferenceSong, vector
from app.matching import base_title
from app.models import Artist, ArtistName, LibrarySong, LibrarySync, Song, User
from app.sources.deezer import mark_background_thread
from app.spotify.client import get_all_playlist_tracks, get_all_saved_tracks, get_my_playlists

logger = logging.getLogger(__name__)

SYNC_MAX_AGE = timedelta(hours=24)
FAILED_RETRY_AFTER = timedelta(hours=1)
SPOTIFY_PAUSE = 0.2  # seconds between Spotify calls, so a sync never bursts
SAVE_CHUNK = 500
LINK_MIN_SAVED = 2  # look up "fans also like" for library artists with this many saved songs
LINK_CHUNK = 40

_lock = threading.Lock()
_running: set[int] = set()
_dates_checked: set[int] = set()
_snapshots: dict[int, tuple[datetime | None, "Snapshot"]] = {}


@dataclass
class Snapshot:
    """What the feed needs to know about a user's library."""

    synced: bool = False
    finished_at: datetime | None = None
    ids: set[str] = field(default_factory=set)
    keys: set[tuple[str, str]] = field(default_factory=set)  # (base title, artist), lowercased
    saved_by_artist: dict[str, int] = field(default_factory=dict)  # lowercased artist name -> saved songs
    artist_names: dict[str, str] = field(default_factory=dict)  # lowercased artist name -> as Spotify writes it
    reference: list[ReferenceSong] = field(default_factory=list)  # library songs with sound data
    playlists: dict[str, set[str]] = field(default_factory=dict)  # owned playlist ID -> its song IDs
    saves: list[tuple[datetime | None, str, list[str]]] = field(default_factory=list)  # last saved, song ID, artist names (lowercased)
    related: dict[str, list[int]] = field(default_factory=dict)  # lowercased artist name -> Deezer IDs fans also like

    def _since(self, period: timedelta | None) -> list[tuple[datetime | None, str, list[str]]]:
        # A library synced before dates were kept has none: use all of it until it's synced again.
        if period is None or not any(saved for saved, _, _ in self.saves):
            return self.saves
        start = _now() - period
        return [save for save in self.saves if save[0] and save[0] >= start]

    def saved_since(self, period: timedelta | None) -> dict[str, int]:
        """Saved songs per artist over the last period (None: ever)."""
        return dict(Counter(name for _, _, names in self._since(period) for name in names))

    def ids_since(self, period: timedelta | None) -> set[str]:
        return {song_id for _, song_id, _ in self._since(period)}

    def links_from(self, saved_by_artist: dict[str, int]) -> dict[int, float]:
        """Deezer artist ID -> how strongly these artists point to them: more artists, with more saved songs, count more."""
        links: dict[int, float] = {}
        for name, saved in saved_by_artist.items():
            for related_id in self.related.get(name, []):
                links[related_id] = links.get(related_id, 0.0) + math.log1p(saved)
        return links


def clear_memory() -> None:
    with _lock:
        _running.clear()
        _dates_checked.clear()
        _snapshots.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(timestamp: datetime) -> datetime:
    return timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=timezone.utc)  # SQLite drops the timezone


def song_keys(name: str, artist_names: list[str]) -> set[tuple[str, str]]:
    """Keys that match the same song under another Spotify ID (single vs. album, "- Remastered"…)."""
    title = base_title(name)
    return {(title, artist.lower()) for artist in artist_names}


def sync_library(db: Session, user: User) -> None:
    """Read the user's whole library from Spotify, store it, and fill in its sound data."""
    sync = db.get(LibrarySync, user.id) or LibrarySync(user_id=user.id)
    sync.status, sync.started_at, sync.finished_at = "running", _now(), None
    db.add(sync)
    db.commit()
    try:
        sources: list[tuple[str, list[dict]]] = [("liked", call_with_fresh_token(user, db, get_all_saved_tracks, pause=SPOTIFY_PAUSE))]
        playlists = call_with_fresh_token(user, db, get_my_playlists)
        for playlist in playlists:
            if playlist["owner"]["id"] != user.spotify_user_id:
                continue  # Spotify doesn't show the contents of other people's playlists
            time.sleep(SPOTIFY_PAUSE)
            sources.append((playlist["id"], call_with_fresh_token(user, db, get_all_playlist_tracks, playlist["id"], pause=SPOTIFY_PAUSE)))

        unique = list({track["id"]: track for _, tracks in sources for track in tracks if track.get("id")}.values())
        songs = [song for start in range(0, len(unique), SAVE_CHUNK) for song in store.save_songs(db, unique[start : start + SAVE_CHUNK])]
        db.query(LibrarySong).filter_by(user_id=user.id).delete()
        rows = {(track["id"], source): track.get("added_at") for source, tracks in sources for track in tracks if track.get("id")}
        db.add_all(
            LibrarySong(user_id=user.id, spotify_id=spotify_id, source=source, added_at=datetime.fromisoformat(added) if added else None)
            for (spotify_id, source), added in rows.items()
        )
        db.commit()
        store.fill_features(db, songs)

        sync.status, sync.songs = "done", len(unique)
        sync.finished_at = sync.last_done_at = _now()
        db.commit()
        logger.info("Library sync for user %s: %d songs", user.id, len(unique))
    except Exception:
        logger.warning("Library sync failed for user %s", user.id, exc_info=True)
        db.rollback()
        sync = db.get(LibrarySync, user.id)
        sync.status, sync.finished_at = "failed", _now()
        db.commit()


def load_links(db: Session, user_id: int, map_fn: store.MapFn, top_artists: list[str] = []) -> None:
    """Fetch the "fans also like" lists of the user's top and saved artists from Deezer, most-saved first, so candidates can
    be ranked by how close they are to the library. Lists are cached for 30 days, so later runs only fetch new ones."""
    saved = snapshot(db, user_id)
    names = top_artists + [
        saved.artist_names[key]
        for key, count in sorted(saved.saved_by_artist.items(), key=lambda item: item[1], reverse=True)
        if count >= LINK_MIN_SAVED
    ]
    isrcs: dict[str, list[str]] = {}
    for song in db.query(Song).filter(Song.spotify_id.in_(saved.ids), Song.isrc.isnot(None)):
        if song.artists:
            isrcs.setdefault(song.artists[0]["name"].lower(), []).append(song.isrc)
    for start in range(0, len(names), LINK_CHUNK):
        chunk = names[start : start + LINK_CHUNK]
        store.artists_by_names(db, chunk, map_fn)
        store.check_artists(db, {name.lower(): isrcs.get(name.lower(), []) for name in chunk}, map_fn)
        artists = store.artists_by_names(db, chunk, map_fn)
        store.related_for(db, list(artists.values()), map_fn)
    with _lock:
        _snapshots.pop(user_id, None)


def needs_sync(sync: LibrarySync | None) -> bool:
    if sync is None:
        return True
    if sync.status == "running" or sync.finished_at is None:
        return False
    age = _now() - _aware(sync.finished_at)
    return age > (SYNC_MAX_AGE if sync.status == "done" else FAILED_RETRY_AFTER)


def finish_guest(db: Session, user_id: int, map_fn: store.MapFn) -> None:
    """The slow half of reading a guest's playlists: how their songs sound and which artists are close to theirs."""
    sync = db.get(LibrarySync, user_id)
    try:
        store.fill_features(db, db.query(Song).join(LibrarySong, LibrarySong.spotify_id == Song.spotify_id).filter(LibrarySong.user_id == user_id).all())
        load_links(db, user_id, map_fn)
        sync.status, sync.finished_at = "done", _now()
        sync.last_done_at = sync.finished_at  # songs picked before this are ranked again
    except Exception:
        db.rollback()
        sync.status, sync.finished_at = "failed", _now()
        raise
    finally:
        db.commit()


def _run(user_id: int) -> None:
    db = SessionLocal()
    try:
        if db.get(User, user_id).is_guest:
            with ThreadPoolExecutor(max_workers=4, initializer=mark_background_thread) as executor:
                finish_guest(db, user_id, executor.map)
            return
        sync_library(db, db.get(User, user_id))
        with ThreadPoolExecutor(max_workers=4, initializer=mark_background_thread) as executor:
            top = call_with_fresh_token(db.get(User, user_id), db, seeds.for_you, seeds.ALL_RANGES)
            load_links(db, user_id, executor.map, [seed.name for seed in top])
    except Exception:
        logger.warning("Loading artist links failed for user %s", user_id, exc_info=True)
    finally:
        db.close()
        with _lock:
            _running.discard(user_id)


def _spawn(user_id: int) -> None:
    threading.Thread(target=_run, args=(user_id,), daemon=True).start()


def _lacks_dates(db: Session, user_id: int) -> bool:
    """Whether the library was read before save dates were kept. Only asked once, so it can't sync over and over."""
    if user_id in _dates_checked:
        return False
    _dates_checked.add(user_id)
    songs = db.query(LibrarySong).filter_by(user_id=user_id)
    return songs.first() is not None and songs.filter(LibrarySong.added_at.isnot(None)).first() is None


def start_if_stale(db: Session, user_id: int) -> None:
    """Start a background sync if the library has never been read, or was read too long ago."""
    with _lock:
        if user_id in _running:
            return
        sync = db.get(LibrarySync, user_id)
        # A "running" row with no live thread is left over from a restart: sync again.
        if not needs_sync(sync) and not (sync and sync.status == "running") and not _lacks_dates(db, user_id):
            return
        _running.add(user_id)
    _spawn(user_id)


def snapshot(db: Session, user_id: int) -> Snapshot:
    """The user's library as of their latest successful sync, cached until the next one succeeds."""
    sync = db.get(LibrarySync, user_id)
    finished = sync.last_done_at if sync else None
    cached = _snapshots.get(user_id)
    if cached and cached[0] == finished:
        return cached[1]
    if finished is None:
        result = Snapshot()
    else:
        rows = db.query(LibrarySong.source, LibrarySong.added_at, Song).join(Song, Song.spotify_id == LibrarySong.spotify_id).filter(LibrarySong.user_id == user_id).all()
        result = Snapshot(synced=True, finished_at=finished)
        counts: Counter[str] = Counter()
        seen: set[str] = set()
        last_saved: dict[str, datetime] = {}
        for _, added_at, song in rows:
            if added_at:
                last_saved[song.spotify_id] = max(_aware(added_at), last_saved.get(song.spotify_id, _aware(added_at)))
        for source, _, song in rows:
            if source != "liked":
                result.playlists.setdefault(source, set()).add(song.spotify_id)
            if song.spotify_id in seen:
                continue
            seen.add(song.spotify_id)
            names = [artist["name"] for artist in song.artists]
            result.ids.add(song.spotify_id)
            result.keys |= song_keys(song.name, names)
            counts.update(name.lower() for name in names)
            result.saves.append((last_saved.get(song.spotify_id), song.spotify_id, [name.lower() for name in names]))
            result.artist_names.update((name.lower(), name) for name in names)
            if sound := vector(store.features_of(song)):
                result.reference.append(ReferenceSong(song.name, names[0] if names else "", sound, song.spotify_id))
        result.saved_by_artist = dict(counts)
        related = db.query(ArtistName.name_key, Artist.related_ids).join(Artist, Artist.deezer_id == ArtistName.deezer_id)
        result.related = {name: related_ids for name, related_ids in related if related_ids}
    _snapshots[user_id] = (finished, result)
    return result


def status(db: Session, user_id: int) -> dict:
    sync = db.get(LibrarySync, user_id)
    if sync is None:
        return {"status": "none", "songs": 0, "finished_at": None}
    return {"status": sync.status, "songs": sync.songs, "finished_at": sync.finished_at.isoformat() if sync.finished_at else None}
