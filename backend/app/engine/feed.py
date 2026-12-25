"""Builds each user's endless discovery feed.

Songs come from two sources: unsaved songs by artists the user already likes ("direct"), and songs by new
artists found by walking Deezer's "fans also like" links ("graph"). The Discovery level sets the mix. Anything
in the user's library or already shown is dropped, and the rest is ranked by how closely it sounds like the
songs the user keeps (their library, a playlist, or before the library sync, their top songs). Extra songs are
kept in an in-memory reserve so the next page and replacements are instant; a background thread refills it.
"""

import logging
import math
from itertools import zip_longest
import random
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
from app.engine import library, reasons, seeds, sound, store, taste
from app.engine.graph import CandidateArtist, pick_balanced, rank_artists
from app.engine.taste import ReferenceSong
from app.engine.variety import interleave, merge_by_share
from app.llm.client import VibeReading, read_vibe
from app.models import Artist, Song, User, UserSong
from app.sources.deezer import mark_background_thread, top_songs, track_details
from app.sources.reccobeats import lookup_by_isrc
from app.spotify.client import get_playlist_name, get_playlist_tracks, get_top_tracks, library_contains

logger = logging.getLogger(__name__)

HITS_TO_SKIP = {"familiar": 0, "mix": 2, "hidden": 3}
DIRECT_SHARE = {"familiar": 0.8, "mix": 0.5, "hidden": 0.2}  # share of songs by artists the user already likes
SONGS_PER_ARTIST = 2
COLD_SEEDS = 6
COLD_SONG_LOOKUPS = 20  # Deezer song lookups for a first page: with the artist lookups, ~45 calls
REFILL_SONG_LOOKUPS = 40
HOP2_PARENTS = 8
DIRECT_POOL = 30  # refills rotate through this many of the user's artists
KNOWN_MIN_SAVED = 2  # an artist with this many saved songs counts as one the user already knows
GRAPH_TASTE_WEIGHT = 0.8  # graph songs: mostly taste, with graph closeness breaking near-ties
VIBE_TASTE_WEIGHT = 0.5
TOP_REFERENCE = (("medium_term", 50), ("short_term", 20))
RESERVE_LOW = 15
TASTE_CACHE_SECONDS = 600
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
    seeds: list[seeds.Seed]  # where the graph walk starts
    known_names: set[str]  # artists the graph source never suggests: the user already knows them
    direct: list[seeds.Seed]  # artists whose own unsaved songs are suggested, best first
    direct_reason: Callable[[str, bool], str]  # (artist, whether they're only featured on the song)
    reference: list[ReferenceSong]  # the songs candidates should sound like
    reference_label: str  # "saved", "top" or a playlist name, for the "why" line
    reason: Callable[[CandidateArtist, list[str]], str]  # graph songs with no sound data
    library: library.Snapshot
    target: dict | None = None  # Find a vibe's target sound
    notice: str | None = None


_executor = ThreadPoolExecutor(max_workers=8)
# Background refills fan out on their own threads, marked so their Deezer calls use the background budget.
_background_executor = ThreadPoolExecutor(max_workers=4, initializer=mark_background_thread)
_lock = threading.Lock()
_reserves: dict[tuple, list[dict]] = {}
_refilling: set[tuple] = set()
_vibe_readings: dict[str, VibeReading] = {}
_tastes: dict[int, tuple[float, list[seeds.Seed], list[ReferenceSong]]] = {}
_penalised: dict[int, set[str]] = {}
_library_seen: dict[int, object] = {}  # the library sync each user's reserves were built with


def set_executor(executor) -> None:
    global _executor, _background_executor
    _executor = _background_executor = executor


def clear_memory() -> None:
    with _lock:
        for cache in (_reserves, _refilling, _vibe_readings, _tastes, _penalised, _library_seen):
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


def _reference(songs: list[Song]) -> list[ReferenceSong]:
    return [
        ReferenceSong(song.name, song.artists[0]["name"] if song.artists else "", vector, song.spotify_id)
        for song in songs
        if (vector := taste.vector(store.features_of(song)))
    ]


def _taste(user: User, db: Session) -> tuple[list[seeds.Seed], list[ReferenceSong]]:
    """The user's For You seeds and their top songs (the taste reference until the library is synced), cached 10 minutes."""
    cached = _tastes.get(user.id)
    if cached and cached[0] > time.monotonic():
        return cached[1], cached[2]
    for_you = call_with_fresh_token(user, db, seeds.for_you)
    top = [track for time_range, limit in TOP_REFERENCE for track in call_with_fresh_token(user, db, get_top_tracks, limit=limit, time_range=time_range)]
    songs = store.save_songs(db, list({track["id"]: track for track in top}.values()))
    store.fill_features(db, songs)
    reference = _reference(songs)
    _tastes[user.id] = (time.monotonic() + TASTE_CACHE_SECONDS, for_you, reference)
    return for_you, reference


def _reading_for(description: str) -> VibeReading:
    key = description.strip().lower()
    if key not in _vibe_readings:
        _vibe_readings[key] = read_vibe(description)
    return _vibe_readings[key]


def _for_you_direct(for_you: list[seeds.Seed], snapshot: library.Snapshot) -> list[seeds.Seed]:
    """Current top artists and most-saved artists, taking turns, so years of saved songs in one genre can't
    drown out what the user plays now (or the other way round)."""
    top = [seed.name for seed in for_you]
    most_saved = [
        snapshot.artist_names.get(key, key)
        for key, saved in sorted(snapshot.saved_by_artist.items(), key=lambda item: item[1], reverse=True)
        if saved >= KNOWN_MIN_SAVED
    ]
    order: list[str] = []
    for pair in zip_longest(top, most_saved):
        order.extend(name for name in pair if name and name.lower() not in {taken.lower() for taken in order})
    return [seeds.Seed(name, 1 / math.sqrt(position + 1)) for position, name in enumerate(order)]


def _plan(user: User, db: Session, params: FeedParams) -> _Plan:
    for_you, top_reference = _taste(user, db)
    snapshot = library.snapshot(db, user.id)
    synced = snapshot.synced and bool(snapshot.reference)
    reference, label = (snapshot.reference, "saved") if synced else (top_reference, "top")
    known = {seed.name.lower() for seed in for_you} | {name for name, saved in snapshot.saved_by_artist.items() if saved >= KNOWN_MIN_SAVED}
    top_names = {seed.name.lower() for seed in for_you}

    def for_you_reason(artist: str, featured: bool) -> str:
        saved = snapshot.saved_by_artist.get(artist.lower(), 0)
        if artist.lower() in top_names or saved < KNOWN_MIN_SAVED:
            return reasons.more_from_top(artist, featured)
        return reasons.more_from_saved(artist, saved, featured)

    plan = _Plan(
        seeds=for_you,
        known_names=known,
        direct=_for_you_direct(for_you, snapshot),
        direct_reason=for_you_reason,
        reference=reference,
        reference_label=label,
        reason=lambda a, tags: reasons.for_you(a.via, a.name),
        library=snapshot,
    )

    if params.tab == "playlist":
        tracks = call_with_fresh_token(user, db, get_playlist_tracks, params.playlist_id)
        name = call_with_fresh_token(user, db, get_playlist_name, params.playlist_id)
        songs = store.save_songs(db, tracks)
        store.fill_features(db, songs)
        in_playlist = snapshot.playlists.get(params.playlist_id)
        playlist_reference = [song for song in snapshot.reference if song.spotify_id in in_playlist] if in_playlist else []
        playlist_seeds = seeds.from_tracks(tracks)
        plan.seeds = plan.direct = playlist_seeds
        plan.known_names = known | {seed.name.lower() for seed in playlist_seeds}
        plan.direct_reason = lambda artist, featured: reasons.more_from_playlist(artist, name, featured)
        plan.reference = playlist_reference or _reference(songs)
        plan.reference_label = name
        plan.reason = lambda artist, tags: reasons.for_playlist(name, tags)
        return plan

    if params.tab == "vibe":
        plan.target = sound.chip_target(params.mood, params.energy, params.activity)
        plan.reason = lambda a, tags: reasons.for_vibe(a.via, a.name)
        if params.vibe:
            try:
                reading = _reading_for(params.vibe)
            except Exception:
                logger.warning("Could not read vibe %r; using chips and taste", params.vibe, exc_info=True)
                plan.notice = VIBE_NOTICE
            else:
                named = [seeds.Seed(artist, 1) for artist in reading.artists]
                named_keys = {artist.lower() for artist in reading.artists}
                plan.seeds = seeds.blend(named, for_you)
                # Artists that fit the description come first, so "lowkey Drake songs" gets Drake.
                plan.direct = named + [seed for seed in plan.direct if seed.name.lower() not in named_keys]
                plan.direct_reason = lambda artist, featured: (
                    reasons.more_from_vibe(artist, featured) if artist.lower() in named_keys else for_you_reason(artist, featured)
                )
                described = {key: getattr(reading, key) for key in sound.SOUND_KEYS}
                plan.target = sound.merge(described, plan.target)
    return plan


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


@dataclass
class _Pick:
    source: str  # "direct" (an artist the user already likes) or "graph" (an artist new to them)
    artist_name: str
    deezer_song: dict
    graph_artist: CandidateArtist | None = None
    neighbourhood: str = ""


def _fresh_songs(songs: list[dict], discovery: str, handled_deezer: set[int], snapshot: library.Snapshot) -> list[dict]:
    """An artist's songs past their biggest hits, never shown before and not in the library (checked by title
    before any lookup is spent on them)."""
    deeper = sorted(songs, key=lambda song: song.get("rank", 0), reverse=True)[HITS_TO_SKIP[discovery] :]
    fresh = [
        song
        for song in deeper
        if song["id"] not in handled_deezer and not library.song_keys(song["title"], [song["artist"]["name"]]) & snapshot.keys
    ]
    return fresh[:SONGS_PER_ARTIST]


def _weighted_sample(pool: list[seeds.Seed], count: int) -> list[seeds.Seed]:
    """count artists drawn without replacement, heavier ones more likely, so refills rotate through the user's artists."""
    return sorted(pool, key=lambda seed: random.random() ** (1 / max(seed.weight, 1e-6)), reverse=True)[:count]


def _direct_picks(db: Session, user_id: int, params: FeedParams, plan: _Plan, budget: int, refill: bool, handled_deezer: set[int], run) -> list[_Pick]:
    if budget <= 0 or not plan.direct:
        return []
    penalised = _penalised.get(user_id, set())
    # Keep the plan's order (a vibe's named artists come first), but artists the user said "Not for me" to go last.
    pool = sorted(plan.direct[:DIRECT_POOL], key=lambda seed: seed.name.lower() in penalised)
    count = math.ceil(budget / SONGS_PER_ARTIST)
    chosen = _weighted_sample(pool, count) if refill else pool[:count]
    resolved = store.artists_by_names(db, [seed.name for seed in chosen], run)
    artists = [(seed.name, resolved[seed.name]) for seed in chosen if seed.name in resolved]
    picks = []
    for (name, artist), songs in zip(artists, run(top_songs, [artist.deezer_id for _, artist in artists])):
        picks.extend(_Pick("direct", name, song) for song in _fresh_songs(songs, params.discovery, handled_deezer, plan.library))
    return picks


def _graph_picks(db: Session, user_id: int, params: FeedParams, plan: _Plan, budget: int, hop2: bool, handled_deezer: set[int], run) -> list[_Pick]:
    if budget <= 0:
        return []
    starting = plan.seeds[: COLD_SEEDS * (2 if hop2 else 1)]
    resolved = store.artists_by_names(db, [seed.name for seed in starting], run)
    starting = [seed for seed in starting if seed.name in resolved]
    if not starting:
        return []
    seed_tuples = [(seed.name, seed.weight, resolved[seed.name].deezer_id) for seed in starting]
    related = _related_dicts(store.related_for(db, [resolved[seed.name] for seed in starting], run))
    penalised = _penalised.get(user_id, set())

    hop2_related = None
    if hop2:
        nearest = rank_artists(seed_tuples, related, plan.known_names, params.discovery, penalised_names=penalised)
        parents = [artist for c in nearest[:HOP2_PARENTS] if (artist := db.get(Artist, c.id))]
        hop2_related = _related_dicts(store.related_for(db, parents, run))

    ranked = rank_artists(seed_tuples, related, plan.known_names, params.discovery, hop2_related, penalised)
    picked = pick_balanced(ranked, [seed.name for seed in starting], math.ceil(budget / SONGS_PER_ARTIST))
    picks = []
    for (artist, seed), songs in zip(picked, run(top_songs, [artist.id for artist, _ in picked])):
        picks.extend(_Pick("graph", artist.name, song, artist, seed) for song in _fresh_songs(songs, params.discovery, handled_deezer, plan.library))
    return picks


def _build(user: User, db: Session, params: FeedParams, plan: _Plan, hop2: bool, background: bool = False) -> list[dict]:
    """Candidate songs for this feed, best first. hop2 walks one step further out (slower, more obscure)."""
    run = (_background_executor if background else _executor).map
    lookups = REFILL_SONG_LOOKUPS if hop2 else COLD_SONG_LOOKUPS
    direct_budget = round(lookups * DIRECT_SHARE[params.discovery])
    handled_spotify, handled_deezer = _handled_songs(db, user.id)
    picks = _direct_picks(db, user.id, params, plan, direct_budget, hop2, handled_deezer, run)
    picks += _graph_picks(db, user.id, params, plan, lookups - direct_budget, hop2, handled_deezer, run)
    if not picks:
        return []

    details = list(run(lambda pick: track_details(pick.deezer_song["id"]) or {}, picks))
    mappings = lookup_by_isrc([detail["isrc"] for detail in details if detail.get("isrc")])
    tracks, pick_of, keys, features = [], {}, set(), {}
    for pick, detail in zip(picks, details):
        mapping = mappings.get(detail.get("isrc"))
        track = _as_track(pick.deezer_song, detail, mapping)
        if track["id"] in handled_spotify or track["id"] in plan.library.ids or track["id"] in pick_of or _song_key(track) in keys:
            continue
        keys.add(_song_key(track))
        tracks.append(track)
        pick_of[track["id"]] = pick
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
    store.save_songs(db, tracks + already_saved, {track_id: pick.deezer_song for track_id, pick in pick_of.items()})
    store.save_features(db, {track_id: values for track_id, values in features.items() if values})
    # Saved songs are recorded so they're never picked again.
    _record(db, user.id, [track["id"] for track in already_saved], feedback="saved")

    graph_top = max((pick.graph_artist.score for pick in picks if pick.graph_artist), default=0.0) or 1.0
    direct, graph = [], []
    for track in tracks:
        pick, track_features = pick_of[track["id"]], features.get(track["id"])
        tags = sound.tags(track_features)
        matched = taste.score(track_features, plan.reference)
        taste_score, nearest = matched if matched else (None, None)
        if plan.target and track_features:
            fit = sound.fit(track_features, plan.target)
            taste_score = fit if taste_score is None else VIBE_TASTE_WEIGHT * taste_score + (1 - VIBE_TASTE_WEIGHT) * fit
        if pick.source == "direct":
            score, fallback = taste_score, 0.0
            featured = pick.deezer_song["artist"]["name"].lower() != pick.artist_name.lower()
            reason = plan.direct_reason(pick.artist_name, featured)
        else:
            fallback = pick.graph_artist.score / graph_top
            score = None if taste_score is None else GRAPH_TASTE_WEIGHT * taste_score + (1 - GRAPH_TASTE_WEIGHT) * fallback
            if nearest:
                reason = reasons.sounds_like(nearest.name, plan.reference_label)
                if params.tab == "vibe":
                    reason = f"Matches your vibe · {reason[0].lower()}{reason[1:]}"
            else:
                reason = plan.reason(pick.graph_artist, tags)
        # Songs with no sound data can't be compared, so they come after the ones that can.
        sort_key = (score is not None, score if score is not None else fallback)
        enriched = {**track, "reason": reason, "sound": _public_sound(track_features), "tags": tags, "source": pick.source}
        (direct if pick.source == "direct" else graph).append((sort_key, enriched, pick))

    direct.sort(key=lambda item: item[0], reverse=True)
    graph.sort(key=lambda item: item[0], reverse=True)
    direct = interleave(direct, group_key=lambda item: item[2].artist_name, artist_key=lambda item: item[2].artist_name)
    graph = interleave(graph, group_key=lambda item: item[2].neighbourhood, artist_key=lambda item: item[2].graph_artist.id)
    merged = merge_by_share(direct, graph, DIRECT_SHARE[params.discovery])
    return [enriched for _, enriched, _ in merged]


def next_tracks(user: User, db: Session, params: FeedParams, limit: int) -> FeedResult:
    """The next songs for this feed: never shown to this user before, best first."""
    key = (user.id, params.key())
    library.start_if_stale(db, user.id)
    synced_at = library.snapshot(db, user.id).finished_at
    handled, _ = _handled_songs(db, user.id)
    with _lock:
        if _library_seen.get(user.id, synced_at) != synced_at:
            # A library sync just finished: songs picked before it were ranked without the library.
            for reserve_key in [k for k in _reserves if k[0] == user.id]:
                del _reserves[reserve_key]
        _library_seen[user.id] = synced_at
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
