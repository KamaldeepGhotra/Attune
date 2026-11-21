"""Builds each user's endless discovery feed.

A page is built by walking Deezer's "fans also like" links out from the user's artists (or a playlist's, or a
vibe's), skipping each artist's biggest hits, mapping the songs to Spotify, dropping anything already shown or
saved, and ranking by artist score and how close each song sounds to the target. Extra songs are kept in an
in-memory reserve so the next page and replacements are instant; a background thread refills it.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from dataclasses import astuple, dataclass

from sqlalchemy.orm import Session

from app.db import SessionLocal
import httpx

from app.dependencies import call_with_fresh_token, refresh_user_token
from app.engine import reasons, seeds, sound, store
from app.engine.graph import CandidateArtist, pick_balanced, rank_artists
from app.engine.variety import interleave
from app.llm.client import VibeReading, read_vibe
from app.models import Artist, Song, User, UserSong
from app.sources.deezer import mark_background_thread, top_songs, track_details
from app.sources.reccobeats import lookup_by_isrc
from app.spotify.client import get_playlist_name, get_playlist_tracks, get_top_tracks, library_contains

logger = logging.getLogger(__name__)

HITS_TO_SKIP = {"familiar": 0, "mix": 2, "hidden": 3}
SONGS_PER_ARTIST = 2
COLD_SEEDS = 6
COLD_ARTISTS = 12
REFILL_ARTISTS = 15  # ~15 Deezer song lists + ~30 song lookups per refill
HOP2_PARENTS = 8
RESERVE_LOW = 15
TASTE_CACHE_SECONDS = 600
ARTIST_WEIGHT = 0.6
SOUND_WEIGHT = 0.4
VIBE_NOTICE = "Couldn't read your description right now — showing your chips and taste instead"


@dataclass(frozen=True)
class FeedParams:
    tab: str
    discovery: str = "mix"
    playlist_id: str | None = None
    vibe: str | None = None
    mood: str | None = None
    energy: str | None = None
    activity: str | None = None

    def key(self) -> tuple:
        return astuple(self)


@dataclass
class FeedResult:
    tracks: list[dict]
    notice: str | None = None
    exhausted: bool = False
    no_seeds: bool = False  # nothing to start from (no listening history yet), as opposed to "ran out of songs"


@dataclass
class _Plan:
    seeds: list[seeds.Seed]
    known_names: set[str]
    target: dict | None
    reason: Callable[[CandidateArtist, list[str]], str]
    notice: str | None = None


_executor = ThreadPoolExecutor(max_workers=8)
# Background refills fan out on their own threads, marked so their Deezer calls use the background budget.
_background_executor = ThreadPoolExecutor(max_workers=4, initializer=mark_background_thread)
_lock = threading.Lock()
_reserves: dict[tuple, list[dict]] = {}
_refilling: set[tuple] = set()
_vibe_readings: dict[str, VibeReading] = {}
_tastes: dict[int, tuple[float, list[seeds.Seed], dict | None]] = {}
_penalised: dict[int, set[str]] = {}


def set_executor(executor) -> None:
    global _executor, _background_executor
    _executor = _background_executor = executor


def clear_memory() -> None:
    with _lock:
        for cache in (_reserves, _refilling, _vibe_readings, _tastes, _penalised):
            cache.clear()


def penalise_artist(user_id: int, artist_name: str) -> None:
    """Show less of an artist after the user says a song of theirs is "Not for me"."""
    with _lock:
        _penalised.setdefault(user_id, set()).add(artist_name.lower())


def _song_key(track: dict) -> tuple:
    # Spotify often lists one song under several track IDs (single vs. album release).
    return track["name"].lower(), tuple(sorted(artist["name"].lower() for artist in track.get("artists", [])))


def _public_sound(features: dict | None) -> dict | None:
    if not features:
        return None
    return {key: features.get(key) for key in ("energy", "valence", "tempo", "acousticness")}


def _taste(user: User, db: Session) -> tuple[list[seeds.Seed], dict | None]:
    """The user's For You seeds and the average sound of their recent top songs, cached for 10 minutes."""
    cached = _tastes.get(user.id)
    if cached and cached[0] > time.monotonic():
        return cached[1], cached[2]
    for_you = call_with_fresh_token(user, db, seeds.for_you)
    top = call_with_fresh_token(user, db, get_top_tracks, limit=20, time_range="short_term")
    songs = store.save_songs(db, top)
    store.fill_features(db, songs)
    target = sound.average([features for song in songs if (features := store.features_of(song))])
    _tastes[user.id] = (time.monotonic() + TASTE_CACHE_SECONDS, for_you, target)
    return for_you, target


def _reading_for(description: str) -> VibeReading:
    key = description.strip().lower()
    if key not in _vibe_readings:
        _vibe_readings[key] = read_vibe(description)
    return _vibe_readings[key]


def _plan(user: User, db: Session, params: FeedParams) -> _Plan:
    for_you, taste_target = _taste(user, db)
    known = {seed.name.lower() for seed in for_you}

    if params.tab == "playlist":
        tracks = call_with_fresh_token(user, db, get_playlist_tracks, params.playlist_id)
        name = call_with_fresh_token(user, db, get_playlist_name, params.playlist_id)
        songs = store.save_songs(db, tracks)
        store.fill_features(db, songs)
        playlist_seeds = seeds.from_tracks(tracks)
        return _Plan(
            seeds=playlist_seeds,
            known_names=known | {seed.name.lower() for seed in playlist_seeds},
            target=sound.average([features for song in songs if (features := store.features_of(song))]),
            reason=lambda artist, tags: reasons.for_playlist(name, tags),
        )

    if params.tab == "vibe":
        chips = sound.chip_target(params.mood, params.energy, params.activity)
        plan = _Plan(seeds=for_you, known_names=known, target=chips, reason=lambda a, tags: reasons.for_vibe(a.via, a.name))
        if params.vibe:
            try:
                reading = _reading_for(params.vibe)
            except Exception:
                logger.warning("Could not read vibe %r; using chips and taste", params.vibe, exc_info=True)
                plan.notice = VIBE_NOTICE
            else:
                plan.seeds = seeds.blend([seeds.Seed(name, 1) for name in reading.artists], for_you)
                described = {key: getattr(reading, key) for key in sound.SOUND_KEYS}
                plan.target = sound.merge(described, chips)
        return plan

    return _Plan(seeds=for_you, known_names=known, target=taste_target, reason=lambda a, tags: reasons.for_you(a.via, a.name))


def _as_dict(artist: Artist) -> dict:
    return {"id": artist.deezer_id, "name": artist.name, "nb_fan": artist.nb_fan}


def _related_dicts(related: dict[int, list[Artist]]) -> dict[int, list[dict]]:
    return {artist_id: [_as_dict(artist) for artist in artists] for artist_id, artists in related.items()}


def _handled_songs(db: Session, user_id: int) -> tuple[set[str], set[int]]:
    """Spotify and Deezer IDs of every song this user has been shown (or that was skipped as already saved)."""
    rows = (
        db.query(UserSong.spotify_id, Song.deezer_id)
        .outerjoin(Song, Song.spotify_id == UserSong.spotify_id)
        .filter(UserSong.user_id == user_id)
        .all()
    )
    return {spotify_id for spotify_id, _ in rows}, {deezer_id for _, deezer_id in rows if deezer_id}


def _record(db: Session, user_id: int, spotify_ids: list[str], feedback: str | None = None) -> None:
    """Remember these songs for this user so they're never picked again. Rows that already exist are left as they are."""
    rows = [{"user_id": user_id, "spotify_id": spotify_id, "feedback": feedback, "shown_at": datetime.now(timezone.utc)} for spotify_id in dict.fromkeys(spotify_ids)]
    if rows:
        statement = store.insert_for(db)(UserSong).values(rows)
        db.execute(statement.on_conflict_do_nothing(index_elements=["user_id", "spotify_id"]))
    db.commit()


def _as_track(deezer_song: dict, details: dict, mapping: dict | None) -> dict:
    """A feed song in Spotify's track shape, built from Deezer's data. Its Spotify ID comes from ReccoBeats
    (by ISRC) when known; otherwise the id is "dz:<deezer id>" and the Spotify version is found only if the
    user adds it. Feeds never use Spotify's search: its rate limit is far too low for that."""
    spotify_id = mapping["spotify_id"] if mapping else None
    album = deezer_song.get("album") or {}
    art = album.get("cover_big") or album.get("cover_medium")
    return {
        "id": spotify_id or f"dz:{deezer_song['id']}",
        "name": deezer_song["title"],
        "artists": [{"name": deezer_song["artist"]["name"]}],
        "album": {"images": [{"url": art}] if art else []},
        "external_urls": {"spotify": f"https://open.spotify.com/track/{spotify_id}"} if spotify_id else {},
        "external_ids": {"isrc": details["isrc"]} if details.get("isrc") else {},
        "uri": f"spotify:track:{spotify_id}" if spotify_id else None,
        "explicit": bool(deezer_song.get("explicit_lyrics")),
    }


def _build(user: User, db: Session, params: FeedParams, plan: _Plan, hop2: bool, background: bool = False) -> list[dict]:
    """Candidate songs for this feed, best first. hop2 walks one step further out (slower, more obscure)."""
    run = (_background_executor if background else _executor).map
    starting = plan.seeds[: COLD_SEEDS * (2 if hop2 else 1)]
    resolved = store.artists_by_names(db, [seed.name for seed in starting], run)
    starting = [seed for seed in starting if seed.name in resolved]
    if not starting:
        return []
    seed_tuples = [(seed.name, seed.weight, resolved[seed.name].deezer_id) for seed in starting]
    related = _related_dicts(store.related_for(db, [resolved[seed.name] for seed in starting], run))
    penalised = _penalised.get(user.id, set())

    hop2_related = None
    if hop2:
        nearest = rank_artists(seed_tuples, related, plan.known_names, params.discovery, penalised_names=penalised)
        parents = [artist for c in nearest[:HOP2_PARENTS] if (artist := db.get(Artist, c.id))]
        hop2_related = _related_dicts(store.related_for(db, parents, run))

    ranked = rank_artists(seed_tuples, related, plan.known_names, params.discovery, hop2_related, penalised)
    picked = pick_balanced(ranked, [seed.name for seed in starting], REFILL_ARTISTS if hop2 else COLD_ARTISTS)
    if not picked:
        return []
    chosen = [artist for artist, _ in picked]
    neighbourhood = {artist.id: seed for artist, seed in picked}

    handled_spotify, handled_deezer = _handled_songs(db, user.id)
    picks: list[tuple[CandidateArtist, dict]] = []
    for artist, songs in zip(chosen, run(top_songs, [artist.id for artist in chosen])):
        # Skip the artist's biggest hits: the songs people already know.
        deeper = sorted(songs, key=lambda song: song.get("rank", 0), reverse=True)[HITS_TO_SKIP[params.discovery] :]
        fresh = [song for song in deeper if song["id"] not in handled_deezer][:SONGS_PER_ARTIST]
        picks.extend((artist, song) for song in fresh)

    details = list(run(lambda pick: track_details(pick[1]["id"]) or {}, picks))
    mappings = lookup_by_isrc([detail["isrc"] for detail in details if detail.get("isrc")])
    tracks, deezer_info, artist_of, keys, features = [], {}, {}, set(), {}
    for (artist, deezer_song), detail in zip(picks, details):
        mapping = mappings.get(detail.get("isrc"))
        track = _as_track(deezer_song, detail, mapping)
        if track["id"] in handled_spotify or track["id"] in artist_of or _song_key(track) in keys:
            continue
        keys.add(_song_key(track))
        tracks.append(track)
        deezer_info[track["id"]] = deezer_song
        artist_of[track["id"]] = artist
        features[track["id"]] = mapping["features"] if mapping else None
    if not tracks:
        return []

    spotify_ids = [track["id"] for track in tracks if track["uri"]]
    try:
        saved = dict(zip(spotify_ids, call_with_fresh_token(user, db, library_contains, spotify_ids))) if spotify_ids else {}
    except httpx.HTTPStatusError as error:
        if error.response.status_code != 429:
            raise
        saved = {}  # Spotify is busy: skip the saved-song check rather than fail the page
    already_saved = [track for track in tracks if saved.get(track["id"])]
    tracks = [track for track in tracks if not saved.get(track["id"])]
    store.save_songs(db, tracks + already_saved, deezer_info)
    store.save_features(db, {track_id: values for track_id, values in features.items() if values})
    # Saved songs are recorded so they're never picked again.
    _record(db, user.id, [track["id"] for track in already_saved], feedback="saved")

    top_score = max(artist.score for artist in chosen) or 1.0
    scored = []
    for track in tracks:
        artist, track_features = artist_of[track["id"]], features.get(track["id"])
        tags = sound.tags(track_features)
        score = ARTIST_WEIGHT * artist.score / top_score + SOUND_WEIGHT * sound.fit(track_features, plan.target)
        enriched = {**track, "reason": plan.reason(artist, tags), "sound": _public_sound(track_features), "tags": tags}
        scored.append((score, enriched, artist))
    scored.sort(key=lambda item: item[0], reverse=True)
    ordered = interleave(scored, group_key=lambda item: neighbourhood[item[2].id], artist_key=lambda item: item[2].id)
    return [enriched for _, enriched, _ in ordered]


def next_tracks(user: User, db: Session, params: FeedParams, limit: int) -> FeedResult:
    """The next songs for this feed: never shown to this user before, best first."""
    key = (user.id, params.key())
    handled, _ = _handled_songs(db, user.id)
    with _lock:
        # Take songs off the front of the reserve in one step, so two quick requests never get the same song.
        reserve = _reserves.setdefault(key, [])
        reserve[:] = [track for track in reserve if track["id"] not in handled]
        tracks = reserve[:limit]
        del reserve[:limit]
    notice, no_seeds = None, False

    if len(tracks) < limit:
        plan = _plan(user, db, params)
        notice, no_seeds = plan.notice, not plan.seeds
        extra: list[dict] = []
        for hop2 in ([] if no_seeds else (False, True)):  # hop 2 only runs here when hop 1 found nothing
            with _lock:
                taken = {track["id"] for track in tracks + extra + _reserves.get(key, [])}
            built = [track for track in _build(user, db, params, plan, hop2) if track["id"] not in taken]
            room = limit - len(tracks)
            tracks, extra = tracks + built[:room], extra + built[room:]
            if tracks:
                break
        with _lock:
            # Merge, don't replace: a background refill may have added songs while this build ran.
            reserve = _reserves.setdefault(key, [])
            present = {track["id"] for track in reserve}
            reserve.extend(track for track in extra if track["id"] not in present)

    _record(db, user.id, [track["id"] for track in tracks])
    with _lock:
        reserve_size = len(_reserves.get(key, []))
    if reserve_size < RESERVE_LOW and not no_seeds:
        _start_refill(user.id, params)
    return FeedResult(tracks=tracks, notice=notice, exhausted=not tracks, no_seeds=no_seeds and not tracks)


def record_feedback(db: Session, user_id: int, spotify_id: str, action: str, playlist_id: str | None = None) -> None:
    """Remember that the user added or rejected a song (also counts as shown, so it never comes back)."""
    row = db.query(UserSong).filter_by(user_id=user_id, spotify_id=spotify_id).one_or_none()
    if row is None:
        row = UserSong(user_id=user_id, spotify_id=spotify_id)
        db.add(row)
    row.feedback = action
    row.feedback_at = datetime.now(timezone.utc)
    row.playlist_id = playlist_id
    db.commit()


def _start_refill(user_id: int, params: FeedParams) -> None:
    key = (user_id, params.key())
    with _lock:
        if key in _refilling:
            return
        _refilling.add(key)
    threading.Thread(target=_refill, args=(user_id, params), daemon=True).start()


def _refill(user_id: int, params: FeedParams) -> None:
    key = (user_id, params.key())
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        built = _build(user, db, params, _plan(user, db, params), hop2=True, background=True)
        with _lock:
            reserve = _reserves.setdefault(key, [])
            present = {track["id"] for track in reserve}
            reserve.extend(track for track in built if track["id"] not in present)
    except Exception:
        logger.warning("Background refill failed for %s", key, exc_info=True)
    finally:
        db.close()
        with _lock:
            _refilling.discard(key)
