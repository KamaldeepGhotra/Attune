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
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from dataclasses import astuple, dataclass, field

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import limits
from app.db import SessionLocal
import httpx

from app.dependencies import call_with_fresh_token, refresh_user_token
from app.engine import library, reasons, seeds, sound, store, taste
from app.engine.graph import CandidateArtist, pick_balanced, rank_artists
from app.engine.taste import ReferenceSong
from app.engine.variety import interleave, merge_by_share
from app.llm.client import VibeReading, read_vibe
from app.matching import base_title, is_christmas
from app.models import Artist, ArtistName, LibrarySong, Song, User, UserSong
from app.sources.deezer import mark_background_thread, search_song, top_songs, track_details
from app.sources.listenbrainz import similar_songs
from app.sources.reccobeats import lookup_by_isrc
from app.spotify.client import get_my_playlists, get_playlist_name, get_playlist_tracks, get_top_tracks, library_contains

logger = logging.getLogger(__name__)

HITS_TO_SKIP = {"familiar": 0, "mix": 2, "hidden": 3}
DIRECT_SHARE = {"familiar": 0.8, "mix": 0.5, "hidden": 0.2}  # share of songs by artists the user already likes
SONGS_PER_ARTIST = 2
WANTED_TOP_SONGS = 100  # how far down an artist's songs to look when the user asks for that artist (Deezer's maximum)
COLD_SEEDS = 6
COLD_SONG_LOOKUPS = 20  # Deezer song lookups for a first page: with the artist lookups, ~45 calls
REFILL_SONG_LOOKUPS = 40
HOP2_PARENTS = 8
DIRECT_POOL = 30  # refills rotate through this many of the user's artists
KNOWN_MIN_SAVED = 2  # an artist with this many saved songs counts as one the user already knows
GRAPH_TASTE_WEIGHT = 0.8  # graph songs: mostly taste, with graph closeness breaking near-ties
LINKED_TASTE_WEIGHT = 0.3  # with library links, closeness leads: it predicts what the user keeps, sound barely does
VIBE_TASTE_WEIGHT = 0.5
ARTIST_DEPTH = {"familiar": 20, "mix": 20, "hidden": 50}  # For You: how far down a new artist's songs to go before moving on
PERIODS = {"6m": timedelta(days=182), "year": timedelta(days=365), "all": None}
PERIOD_RANGES = {"6m": ("medium_term", "short_term"), "year": seeds.ALL_RANGES, "all": seeds.ALL_RANGES}
TOP_ARTIST_SAVES = 5  # an artist the user plays now steers new artists at least as much as one with this many saves
SAME_SIDE = 0.2  # artists sharing this much of their "fans also like" lists belong to the same side of the user's taste
MIN_PERIOD_REFERENCE = 30
RECENT_ADDS = 3  # For You: the artists of the latest adds lead right away; more than this crowds out what the user plays
GROUPS = 5  # For You: playlists one page draws from
GROUP_MIN_SONGS = 8
GROUP_SONGS = 25  # a playlist's newest songs, used to find songs played alongside them
GROUP_HITS_TO_SKIP = {"familiar": 0, "mix": 0, "hidden": 3}  # most-played unsaved songs of a playlist's artists
MATCHES_TO_SKIP = {"familiar": 0, "mix": 2, "hidden": 10}  # the closest matches are the ones the user likely knows
KNOWN_REJECTS = 2  # one "Not for me" is about the song when the user likes the artist; this many are about the artist
PASSED_OVER_NEW = 2  # For You: a new artist goes behind the others after this many songs shown and not added
PASSED_OVER_KNOWN = 4
LABEL_MIN_SONGS = 5
GUEST_SEEDS = 40  # as many artists as Spotify's top artists give for a logged-in user
PENALISED_WEIGHT = 0.3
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
    source: str = "both"  # whose songs: "new" artists, "known" artists, or "both" (mixed by Discovery level)
    period: str = "year"  # For You: which saves and plays count as the user's taste: "6m", "year" or "all"

    def key(self) -> tuple:
        return astuple(self)

    def direct_share(self) -> float:
        """The share of songs by artists the user already likes."""
        if self.tab == "vibe" and self.source == "new":
            return DIRECT_SHARE[self.discovery]  # here "direct" is the artists Gemini suggested, minus those the user knows
        return {"new": 0.0, "known": 1.0}.get(self.source, DIRECT_SHARE[self.discovery])


@dataclass
class FeedResult:
    tracks: list[dict]
    notice: str | None = None
    exhausted: bool = False
    no_seeds: bool = False  # nothing to start from (no listening history yet), as opposed to "ran out of songs"


@dataclass
class _Group:
    """A playlist the user has added to lately. For You picks for one at a time: each is one mood, the library isn't."""

    name: str
    songs: list[Song]  # newest first


@dataclass
class _Plan:
    seeds: list[seeds.Seed]  # where the graph walk starts
    known_names: set[str]  # artists the graph source never suggests: the user already knows them
    direct: list[seeds.Seed]  # artists whose own unsaved songs are suggested, best first
    direct_reason: Callable[[str, bool], str]  # (artist, whether they're only featured on the song)
    reference: list[ReferenceSong]  # the songs candidates should sound like
    reason: Callable[[CandidateArtist], str]  # why a graph song was suggested
    library: library.Snapshot
    penalised: set[str] = field(default_factory=set)  # lowercased artists the user said "Not for me" to
    links: dict[int, float] | None = None  # For You: how strongly the library points to each artist
    wanted: list[seeds.Seed] = field(default_factory=list)  # Find a vibe: artists asked for by name; their songs lead
    deep_cuts: bool = False  # Find a vibe: the user asked for lesser-known songs
    groups: list[_Group] = field(default_factory=list)  # For You: the playlists to pick for
    target: dict | None = None  # Find a vibe's target sound
    notice: str | None = None


_executor = ThreadPoolExecutor(max_workers=8)
# Background refills fan out on their own threads, marked so their Deezer calls use the background budget.
_background_executor = ThreadPoolExecutor(max_workers=4, initializer=mark_background_thread)
_lock = threading.Lock()
_reserves: dict[tuple, list[dict]] = {}
_handed_out: dict[tuple, dict[str, dict]] = {}  # songs sent to the browser but not yet reported as seen
_refilling: set[tuple] = set()
_vibe_readings: dict[str, VibeReading] = {}
_tastes: dict[tuple, tuple[float, list[seeds.Seed], list[ReferenceSong]]] = {}
_playlist_names: dict[int, tuple[float, dict[str, str]]] = {}
_open_for_you: dict[int, FeedParams] = {}  # the For You list each user loaded last
_outdated: set[tuple] = set()  # lists whose reserve was picked before the user's latest add
_library_seen: dict[int, object] = {}  # the library sync each user's reserves were built with


def set_executor(executor) -> None:
    global _executor, _background_executor
    _executor = _background_executor = executor


def clear_memory() -> None:
    with _lock:
        for cache in (_reserves, _handed_out, _refilling, _vibe_readings, _tastes, _playlist_names, _open_for_you, _outdated, _library_seen):
            cache.clear()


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


def _taste(user: User, db: Session, time_ranges: tuple[str, ...] = ("medium_term", "short_term")) -> tuple[list[seeds.Seed], list[ReferenceSong]]:
    """The user's For You seeds and their top songs (the taste reference until the library is synced), cached 10 minutes."""
    key = (user.id, time_ranges)
    cached = _tastes.get(key)
    if cached and cached[0] > time.monotonic():
        return cached[1], cached[2]
    if user.is_guest:  # their playlists are all there is to go on, and are already kept in memory
        saved = library.snapshot(db, user.id)
        most_saved = Counter(saved.saved_by_artist).most_common(GUEST_SEEDS)
        return [seeds.Seed(saved.artist_names[name], songs) for name, songs in most_saved], []
    for_you = call_with_fresh_token(user, db, seeds.for_you, time_ranges)
    top = [track for time_range, limit in TOP_REFERENCE for track in call_with_fresh_token(user, db, get_top_tracks, limit=limit, time_range=time_range)]
    songs = store.save_songs(db, list({track["id"]: track for track in top}.values()))
    store.fill_features(db, songs)
    reference = _reference(songs)
    _tastes[key] = (time.monotonic() + TASTE_CACHE_SECONDS, for_you, reference)
    return for_you, reference


def _reading_for(description: str, user: User) -> VibeReading:
    key = description.strip().lower()
    if key not in _vibe_readings:
        if user.is_guest and not (limits.VIBES_PER_GUEST.allow(user.spotify_user_id) and limits.GUEST_VIBES.allow()):
            raise RuntimeError("Guest limit for reading descriptions reached")
        _vibe_readings[key] = read_vibe(description)
    return _vibe_readings[key]


def _for_you_direct(for_you: list[seeds.Seed], saved_by_artist: dict[str, int], artist_names: dict[str, str], added: list[str] = []) -> list[seeds.Seed]:
    """Recently added artists, current top artists and most-saved artists, taking turns, so years of saved songs in one genre can't
    drown out what the user plays now (or the other way round)."""
    top = [seed.name for seed in for_you]
    most_saved = [
        artist_names.get(key, key)
        for key, saved in sorted(saved_by_artist.items(), key=lambda item: item[1], reverse=True)
        if saved >= KNOWN_MIN_SAVED
    ]
    order: list[str] = []
    for pair in zip_longest(added, top, most_saved):
        order.extend(name for name in pair if name and name.lower() not in {taken.lower() for taken in order})
    return [seeds.Seed(name, 1 / math.sqrt(position + 1)) for position, name in enumerate(order)]


def _take_turns(artists: list[seeds.Seed], related: dict[str, set[int]]) -> list[seeds.Seed]:
    """The same artists, one from each side of the user's taste (say rap, Punjabi, folk) at a time, so the biggest
    side can't crowd out the others. Artists are on the same side when their fans like many of the same artists."""
    sides: list[list[seeds.Seed]] = []
    for artist in artists:
        fans_like = related.get(artist.name.lower(), set())

        def overlap(side: list[seeds.Seed]) -> float:
            others = [related.get(member.name.lower(), set()) for member in side]
            return max(len(fans_like & other) / (min(len(fans_like), len(other)) or 1) for other in others)

        closest = max(sides, key=overlap, default=None)
        if closest and overlap(closest) >= SAME_SIDE:
            closest.append(artist)
        else:
            sides.append([artist])
    turns = [artist for turn in zip_longest(*sides) for artist in turn if artist]
    return [seeds.Seed(artist.name, 1 / math.sqrt(position + 1)) for position, artist in enumerate(turns)]


@dataclass
class _Feedback:
    added: list[tuple[datetime, str]]  # (when, artist), newest first
    balance: Counter  # lowercased artist name -> songs rejected minus songs added

    def penalised(self, known_names: set[str]) -> set[str]:
        return {name for name, rejects in self.balance.items() if rejects >= (KNOWN_REJECTS if name in known_names else 1)}

    def added_since(self, period: timedelta | None) -> list[str]:
        """Artists of the latest adds, each once, leaving out those rejected as often as added."""
        start = datetime.now(timezone.utc) - period if period else None
        names: dict[str, str] = {}
        for when, artist in self.added:
            if (start is None or when >= start) and self.balance[artist.lower()] < 0:
                names.setdefault(artist.lower(), artist)
        return list(names.values())[:RECENT_ADDS]


def _feedback(db: Session, user_id: int) -> _Feedback:
    rows = (
        db.query(UserSong.feedback, UserSong.feedback_at, Song.artists)
        .join(Song, Song.spotify_id == UserSong.spotify_id)
        .filter(UserSong.user_id == user_id, UserSong.feedback.in_(("added", "rejected")))
        .order_by(UserSong.feedback_at.desc())
        .all()
    )
    result = _Feedback(added=[], balance=Counter())
    for action, when, artists in rows:
        if not artists:
            continue
        name = artists[0]["name"]
        result.balance[name.lower()] += 1 if action == "rejected" else -1
        if action == "added":
            result.added.append((when if when.tzinfo else when.replace(tzinfo=timezone.utc), name))
    return result


def _groups(user: User, db: Session, period: timedelta | None) -> list[_Group]:
    """The user's playlists added to within the period, latest first, including songs added here since the last sync."""
    rows = [
        (source, song, added_at)
        for source, song, added_at in db.query(LibrarySong.source, Song, LibrarySong.added_at)
        .join(Song, Song.spotify_id == LibrarySong.spotify_id)
        .filter(LibrarySong.user_id == user.id, LibrarySong.source != "liked", LibrarySong.added_at.isnot(None))
    ] + [
        (playlist_id, song, added_at)
        for playlist_id, song, added_at in db.query(UserSong.playlist_id, Song, UserSong.feedback_at)
        .join(Song, Song.spotify_id == UserSong.spotify_id)
        .filter(UserSong.user_id == user.id, UserSong.feedback == "added", UserSong.playlist_id.isnot(None))
    ]
    by_playlist: dict[str, list[tuple[datetime, Song]]] = {}
    for playlist_id, song, added_at in rows:
        when = added_at if added_at.tzinfo else added_at.replace(tzinfo=timezone.utc)
        by_playlist.setdefault(playlist_id, []).append((when, song))
    for playlist_id, songs in by_playlist.items():
        # A song added here shows up again, sometimes under another ID, once the library is synced. Keep its latest entry.
        songs.sort(key=lambda item: item[0])
        latest = {(base_title(song.name), song.artists[0]["name"].lower() if song.artists else ""): (when, song) for when, song in songs}
        by_playlist[playlist_id] = sorted(latest.values(), key=lambda item: item[0], reverse=True)
    start = datetime.now(timezone.utc) - period if period else None
    active = {
        playlist_id: songs
        for playlist_id, songs in by_playlist.items()
        if len(songs) >= GROUP_MIN_SONGS and (start is None or songs[0][0] >= start)
    }
    if not active:
        return []
    cached = _playlist_names.get(user.id)
    if not cached or cached[0] <= time.monotonic():
        if user.is_guest:
            names = {playlist_id: call_with_fresh_token(user, db, get_playlist_name, playlist_id) for playlist_id in active}
        else:
            names = {playlist["id"]: playlist["name"] for playlist in call_with_fresh_token(user, db, get_my_playlists)}
        cached = _playlist_names[user.id] = (time.monotonic() + TASTE_CACHE_SECONDS, names)
    latest_first = sorted(active, key=lambda playlist_id: active[playlist_id][0][0], reverse=True)
    return [_Group(cached[1][playlist_id].strip(), [song for _, song in active[playlist_id]]) for playlist_id in latest_first if playlist_id in cached[1]]


def _demote(artists: list[seeds.Seed], penalised: set[str]) -> list[seeds.Seed]:
    """The same artists in the same order, but the ones the user said "Not for me" to go last and count less."""
    liked = [seed for seed in artists if seed.name.lower() not in penalised]
    return liked + [seeds.Seed(seed.name, seed.weight * PENALISED_WEIGHT) for seed in artists if seed.name.lower() in penalised]


def _plan(user: User, db: Session, params: FeedParams) -> _Plan:
    for_you, top_reference = _taste(user, db, PERIOD_RANGES[params.period]) if params.tab == "for_you" else _taste(user, db)
    snapshot = library.snapshot(db, user.id)
    synced = snapshot.synced and bool(snapshot.reference)
    reference = snapshot.reference if synced else top_reference
    known = {seed.name.lower() for seed in for_you} | {name for name, saved in snapshot.saved_by_artist.items() if saved >= KNOWN_MIN_SAVED}
    top_names = set() if user.is_guest else {seed.name.lower() for seed in for_you}

    feedback = _feedback(db, user.id)
    added = feedback.added_since(PERIODS[params.period]) if params.tab == "for_you" else []
    added_names = {name.lower() for name in added}

    def for_you_reason(artist: str, featured: bool) -> str:
        if user.is_guest:
            return reasons.more_from_playlist(artist, "your playlists", featured)
        saved = snapshot.saved_by_artist.get(artist.lower(), 0)
        if artist.lower() in added_names - top_names and saved < KNOWN_MIN_SAVED:
            return reasons.more_from_added(artist, featured)
        if artist.lower() in top_names or saved < KNOWN_MIN_SAVED:
            return reasons.more_from_top(artist, featured)
        return reasons.more_from_saved(artist, saved, featured)

    plan = _Plan(
        seeds=for_you,
        known_names=known,
        direct=_for_you_direct(for_you, snapshot.saved_by_artist, snapshot.artist_names),
        direct_reason=for_you_reason,
        reference=reference,
        reason=lambda a: reasons.for_you(a.via, a.name),
        library=snapshot,
        penalised=feedback.penalised(known),
    )

    if params.tab == "for_you":
        period = PERIODS[params.period]
        saved = snapshot.saved_since(period)
        related = {name: set(ids) for name, ids in snapshot.related.items()}
        plan.direct = plan.seeds = _demote(
            _take_turns(_for_you_direct(for_you, saved, snapshot.artist_names, added), related), plan.penalised
        )
        plan.known_names = known | added_names
        plan.groups = _groups(user, db, period)
        plan.links = snapshot.links_from({**saved, **{name: max(saved.get(name, 0), TOP_ARTIST_SAVES) for name in top_names | added_names}})
        if synced:
            in_period = snapshot.ids_since(period)
            recent = [song for song in snapshot.reference if song.spotify_id in in_period]
            plan.reference = recent if len(recent) >= MIN_PERIOD_REFERENCE else plan.reference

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
        return plan

    if params.tab == "vibe":
        plan.target = sound.chip_target(params.mood, params.energy, params.activity)
        plan.reason = lambda a: reasons.for_vibe(a.via, a.name)
        if params.vibe:
            try:
                reading = _reading_for(params.vibe, user)
            except Exception:
                logger.warning("Could not read vibe %r; using chips and taste", params.vibe, exc_info=True)
                plan.notice = VIBE_NOTICE
            else:
                wanted_keys = {artist.lower() for artist in reading.wanted_artists}
                plan.wanted = [seeds.Seed(artist, 1) for artist in reading.wanted_artists]
                plan.deep_cuts = reading.deep_cuts
                named = plan.wanted + [seeds.Seed(artist, 1) for artist in reading.artists if artist.lower() not in wanted_keys]
                named_keys = {seed.name.lower() for seed in named}
                plan.seeds = seeds.blend(named, for_you)
                # Artists that fit the description come first. The ones asked for by name have their own list, which
                # the Show switch never hides; it only decides which of the others to use.
                others = named + [seed for seed in plan.direct if seed.name.lower() not in named_keys]
                plan.direct = [
                    seed
                    for seed in others
                    if seed.name.lower() not in wanted_keys
                    and (params.source == "both" or (seed.name.lower() in known) == (params.source == "known"))
                ]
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


def _wrong_energy(db: Session, energy: str) -> set[int]:
    """Deezer IDs of songs known to be outside the chosen energy."""
    low, high = sound.ENERGY_RANGES[energy]
    rows = db.query(Song.deezer_id).filter(Song.deezer_id.isnot(None), or_(Song.energy < low, Song.energy > high))
    return {deezer_id for (deezer_id,) in rows}


def _ignored_by_artist(db: Session, user_id: int) -> dict[int, int]:
    """Songs shown and not added, per Deezer artist. Artists the user has added a song by are left out."""
    rows = (
        db.query(Song.deezer_artist_id, UserSong.feedback)
        .join(UserSong, UserSong.spotify_id == Song.spotify_id)
        .filter(UserSong.user_id == user_id, Song.deezer_artist_id.isnot(None))
        .all()
    )
    added = {artist_id for artist_id, feedback in rows if feedback == "added"}
    return dict(Counter(artist_id for artist_id, _ in rows if artist_id not in added))


def _passed_over(db: Session, user_id: int) -> Counter:
    """Songs shown and not added per artist (lowercased) since the user last added one of theirs."""
    rows = (
        db.query(Song.artists, UserSong.feedback)
        .join(UserSong, UserSong.spotify_id == Song.spotify_id)
        .filter(UserSong.user_id == user_id)
        .order_by(UserSong.shown_at, UserSong.id)
    )
    passed: Counter = Counter()
    for artists, feedback in rows:
        if not artists or feedback == "saved":  # "saved" songs were never on screen
            continue
        name = artists[0]["name"].lower()
        if feedback == "added":
            del passed[name]
        else:
            passed[name] += 1
    return passed


def _is_label(own_songs: list[dict]) -> bool:
    """Labels and collectives (Quality Control) have an artist page where every song is credited to someone else too."""
    return len(own_songs) >= LABEL_MIN_SONGS and all(len(song.get("contributors", [])) > 1 for song in own_songs)


def _record(db: Session, user_id: int, spotify_ids: list[str], feedback: str | None = None) -> None:
    """Remember these songs for this user so they're never picked again. Rows that already exist are left as they are."""
    rows = [{"user_id": user_id, "spotify_id": spotify_id, "feedback": feedback, "shown_at": datetime.now(timezone.utc)} for spotify_id in dict.fromkeys(spotify_ids)]
    if rows:
        statement = store.insert_for(db)(UserSong).values(rows)
        db.execute(statement.on_conflict_do_nothing(index_elements=["user_id", "spotify_id"]))
    db.commit()


def mark_seen(db: Session, user_id: int, spotify_ids: list[str]) -> None:
    """These songs were really on the user's screen, so they're never suggested again."""
    _record(db, user_id, spotify_ids)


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
    wanted: bool = False  # by an artist the user asked for by name
    reason: str | None = None  # For You from playlists: already known when picked


def _fresh_songs(songs: list[dict], discovery: str, handled_deezer: set[int], snapshot: library.Snapshot, limit: int | None = SONGS_PER_ARTIST, depth: int | None = None) -> list[dict]:
    """An artist's songs past their biggest hits (and no further down than depth), never shown before and not in the library (checked by title
    before any lookup is spent on them)."""
    deeper = sorted(songs, key=lambda song: song.get("rank", 0), reverse=True)[HITS_TO_SKIP[discovery] : depth]
    fresh = [
        song
        for song in deeper
        if song["id"] not in handled_deezer and not library.song_keys(song["title"], [song["artist"]["name"]]) & snapshot.keys
    ]
    return fresh[:limit]


def _wanted_picks(db: Session, params: FeedParams, plan: _Plan, budget: int, handled_deezer: set[int], run) -> list[_Pick]:
    """Songs by the artists the user asked for by name, up to the whole budget. Deep cuts start from the least popular."""
    if not plan.wanted:
        return []
    resolved = store.artists_by_names(db, [seed.name for seed in plan.wanted], run)
    artists = [(seed.name, resolved[seed.name]) for seed in plan.wanted if seed.name in resolved]
    if not artists:
        return []
    each = math.ceil(budget / len(artists))
    picks = []
    for (name, artist), songs in zip(artists, run(lambda artist_id: top_songs(artist_id, WANTED_TOP_SONGS), [artist.deezer_id for _, artist in artists])):
        fresh = _fresh_songs(songs, params.discovery, handled_deezer, plan.library, limit=None)
        if plan.deep_cuts:
            fresh.reverse()
        picks.extend(_Pick("direct", name, song, wanted=True) for song in fresh[:each])
    return picks[:budget]


def _weighted_sample(pool: list[seeds.Seed], count: int) -> list[seeds.Seed]:
    """count artists drawn without replacement, heavier ones more likely, so refills rotate through the user's artists."""
    return sorted(pool, key=lambda seed: random.random() ** (1 / max(seed.weight, 1e-6)), reverse=True)[:count]


def _direct_picks(db: Session, user_id: int, params: FeedParams, plan: _Plan, budget: int, refill: bool, handled_deezer: set[int], run) -> list[_Pick]:
    if budget <= 0 or not plan.direct:
        return []
    # Keep the plan's order: a vibe's named artists come first.
    pool = _demote(plan.direct[:DIRECT_POOL], plan.penalised)
    count = math.ceil(budget / SONGS_PER_ARTIST)
    chosen = _weighted_sample(pool, count) if refill else pool[:count]
    resolved = store.artists_by_names(db, [seed.name for seed in chosen], run)
    artists = [(seed.name, resolved[seed.name]) for seed in chosen if seed.name in resolved]
    picks = []
    for (name, artist), songs in zip(artists, run(top_songs, [artist.deezer_id for _, artist in artists])):
        fresh = _fresh_songs(songs, params.discovery, handled_deezer, plan.library, limit=None)
        if params.tab == "for_you":
            fresh = [song for song in fresh if not is_christmas(song["title"])]
            fresh.sort(key=lambda song: song["artist"]["name"].lower() != name.lower())  # their own songs before guest spots
        picks.extend(_Pick("direct", name, song) for song in fresh[:SONGS_PER_ARTIST])
    return picks


def _graph_picks(db: Session, user_id: int, params: FeedParams, plan: _Plan, budget: int, hop2: bool, handled_deezer: set[int], run) -> list[_Pick]:
    if budget <= 0:
        return []
    for_you = params.tab == "for_you"
    if hop2 and for_you:
        starting = _weighted_sample(plan.seeds[:DIRECT_POOL], COLD_SEEDS * 2)  # so refills don't always start from the same artists
    else:
        starting = plan.seeds[: COLD_SEEDS * (2 if hop2 else 1)]
    ignored = _ignored_by_artist(db, user_id) if for_you else None
    resolved = store.artists_by_names(db, [seed.name for seed in starting], run)
    starting = [seed for seed in starting if seed.name in resolved]
    if not starting:
        return []
    seed_tuples = [(seed.name, seed.weight, resolved[seed.name].deezer_id) for seed in starting]
    related = _related_dicts(store.related_for(db, [resolved[seed.name] for seed in starting], run))

    hop2_related = None
    if hop2:
        nearest = rank_artists(seed_tuples, related, plan.known_names, params.discovery, penalised_names=plan.penalised, links=plan.links, ignored=ignored)
        parents = [artist for c in nearest[:HOP2_PARENTS] if (artist := db.get(Artist, c.id))]
        hop2_related = _related_dicts(store.related_for(db, parents, run))

    ranked = rank_artists(seed_tuples, related, plan.known_names, params.discovery, hop2_related, plan.penalised, plan.links, ignored)
    picked = pick_balanced(ranked, [seed.name for seed in starting], math.ceil(budget / SONGS_PER_ARTIST))
    picks = []
    for (artist, seed), songs in zip(picked, run(top_songs, [artist.id for artist, _ in picked])):
        # Only their own songs: "Fans of Drake also listen to DJ Khaled" says nothing about a song he's a guest on.
        songs = [song for song in songs if song["artist"]["id"] == artist.id]
        if for_you:
            if _is_label(songs):
                continue
            songs = [song for song in songs if not is_christmas(song["title"])]
        fresh = _fresh_songs(songs, params.discovery, handled_deezer, plan.library, depth=ARTIST_DEPTH[params.discovery] if for_you else None)
        picks.extend(_Pick("graph", artist.name, song, artist, seed) for song in fresh)
    return picks


def _shown_keys(db: Session, user_id: int) -> set[tuple[str, str]]:
    """Titles already shown, so another version of the same song isn't suggested."""
    rows = db.query(Song.name, Song.artists).join(UserSong, UserSong.spotify_id == Song.spotify_id).filter(UserSong.user_id == user_id)
    return {key for name, artists in rows for key in library.song_keys(name, [artist["name"] for artist in artists])}


def _group_picks(db: Session, user_id: int, params: FeedParams, plan: _Plan, budget: int, refill: bool, handled_deezer: set[int], run) -> list[_Pick]:
    """For You from the user's playlists, one playlist at a time: songs people play alongside its songs, popular
    unsaved songs by its artists and, where there's no listening data (Punjabi, UK rap), artists its fans also like."""
    groups = random.sample(plan.groups, min(GROUPS, len(plan.groups))) if refill else plan.groups[:GROUPS]
    quota = math.ceil(budget / len(groups))
    known_quota = round(quota * params.direct_share())
    taken = plan.library.keys | _shown_keys(db, user_id)
    passed_over = _passed_over(db, user_id)
    names_of = {song.spotify_id: (song.artists[0]["name"], base_title(song.name)) for group in groups for song in group.songs[:GROUP_SONGS] if song.artists}
    similar = similar_songs(list(names_of.values()), run)
    # Deezer can spell a known artist differently ("JAY Z" for JAŸ-Z), so new artists are checked by ID too.
    known_ids = {artist_id for (artist_id,) in db.query(ArtistName.deezer_id).filter(ArtistName.name_key.in_(plan.known_names))}
    picks: list[_Pick] = []
    used_artists: set[str] = set()

    def matches(group: _Group) -> tuple[list[tuple], list[tuple]]:
        """(by artists the user knows, by new artists), best first: (artist, title, playlist songs that led to it)."""
        scores: Counter = Counter()
        found: dict[tuple, tuple[str, str, list[str]]] = {}
        for song in group.songs[:GROUP_SONGS]:
            counted: set[tuple[str, str]] = set()  # ListenBrainz can list several recordings of one song
            for artist, title, score in sorted(similar.get(names_of.get(song.spotify_id), []), key=lambda match: -match[2]):
                key = (artist.lower(), base_title(title))
                if key in counted:
                    continue
                counted.add(key)
                scores[key] += score
                led_by = found.setdefault(key, (artist, title, []))[2]
                if song.name not in led_by:
                    led_by.append(song.name)
        known, new = [], []
        for key, _ in scores.most_common()[MATCHES_TO_SKIP[params.discovery] :]:
            artist, title, led_by = found[key]
            lead = re.split(r",| & | feat\.? | ft\.? | featuring | with ", artist.lower())[0]
            credited = [artist.lower(), lead]
            if library.song_keys(title, credited) & taken or set(credited) & plan.penalised or is_christmas(title):
                continue
            (known if set(credited) & plan.known_names else new).append((artist, title, led_by))
        known.sort(key=lambda match: passed_over[match[0].lower()] >= PASSED_OVER_KNOWN)
        new.sort(key=lambda match: passed_over[match[0].lower()] >= PASSED_OVER_NEW)
        return known, new

    def find(group: _Group, wanted: list[tuple], count: int, source: str) -> list[_Pick]:
        one_each = list({artist.lower(): (artist, title, led_by) for artist, title, led_by in reversed(wanted)}.values())[::-1]
        chosen = [item for item in one_each if item[0].lower() not in used_artists][:count]
        result = []
        for (artist, _, led_by), song in zip(chosen, run(lambda item: search_song(item[0], item[1]), chosen)):
            is_known = bool(song) and song["artist"]["name"].lower() in plan.known_names
            if song and song["id"] not in handled_deezer and is_known == (source == "direct"):
                used_artists.add(artist.lower())
                result.append(_Pick(source, song["artist"]["name"], song, neighbourhood=group.name, reason=reasons.played_with(led_by, group.name)))
        return result

    def by_artists(group: _Group, artists: list[tuple[str, int, str]], count: int, source: str) -> list[_Pick]:
        """The most-played song not saved or shown yet of each (name, Deezer ID, reason)."""
        waiting = [item for item in artists if item[0].lower() not in used_artists]
        result = []
        for _ in range(2):  # a second try replaces labels and artists with nothing left
            chosen, waiting = waiting[: count - len(result)], waiting[count - len(result) :]
            for (name, artist_id, reason), songs in zip(chosen, run(top_songs, [artist_id for _, artist_id, _ in chosen])):
                own = sorted((song for song in songs if song["artist"]["id"] == artist_id), key=lambda song: song.get("rank", 0), reverse=True)
                if source == "graph" and _is_label(own):
                    continue
                fresh = [
                    song
                    for song in own[GROUP_HITS_TO_SKIP[params.discovery] :]
                    if song["id"] not in handled_deezer and not library.song_keys(song["title"], [name]) & taken and not is_christmas(song["title"])
                ]
                if fresh:
                    used_artists.add(name.lower())
                    result.append(_Pick(source, name, fresh[0], neighbourhood=group.name, reason=reason))
        return result

    for group in groups:
        known, new = matches(group)
        counts = Counter(song.artists[0]["name"] for song in group.songs if song.artists)
        artists = [seeds.Seed(name, songs / (1 + passed_over[name.lower()])) for name, songs in counts.most_common() if name.lower() not in plan.penalised]
        artists.sort(key=lambda seed: seed.weight, reverse=True)
        if refill:
            artists = _weighted_sample(artists, len(artists))
        artists = artists[:DIRECT_POOL]
        resolved = store.artists_by_names(db, [seed.name for seed in artists[: quota * 2]], run)
        in_group = [(seed.name, resolved[seed.name].deezer_id, reasons.more_from_playlist(seed.name, group.name)) for seed in artists if seed.name in resolved]

        known_picks = find(group, known, known_quota // 2, "direct")
        known_picks = by_artists(group, in_group, known_quota - len(known_picks), "direct") + known_picks
        new_quota = quota - known_quota
        new_picks = find(group, new, new_quota, "graph")
        if len(new_picks) < new_quota:
            starting = [(seed.name, seed.weight, resolved[seed.name].deezer_id) for seed in artists if seed.name in resolved][:COLD_SEEDS]
            related = _related_dicts(store.related_for(db, [resolved[name] for name, _, _ in starting], run))
            fame = "hidden" if params.discovery == "hidden" else "familiar"
            near = rank_artists(starting, related, plan.known_names, fame, penalised_names=plan.penalised, ignored=_ignored_by_artist(db, user_id))
            near = [artist for artist in near if artist.id not in known_ids]
            # One shared artist is thin evidence; artists the user keeps passing on go last.
            near.sort(key=lambda artist: (passed_over[artist.name.lower()] >= PASSED_OVER_NEW, len(artist.via) < 2))
            new_picks += by_artists(group, [(a.name, a.id, reasons.for_you(a.via, a.name)) for a in near], new_quota - len(new_picks), "graph")
        picks += merge_by_share(known_picks, new_picks, params.direct_share())
    return picks


def _build(user: User, db: Session, params: FeedParams, plan: _Plan, hop2: bool, background: bool = False) -> list[dict]:
    """Candidate songs for this feed, best first. hop2 walks one step further out (slower, more obscure)."""
    run = (_background_executor if background else _executor).map
    lookups = REFILL_SONG_LOOKUPS if hop2 else COLD_SONG_LOOKUPS
    handled_spotify, handled_deezer = _handled_songs(db, user.id)
    with _lock:
        handed_out = set(_handed_out.get((user.id, params.key()), {}))
    # Songs in the open list count as handled too, or a build could keep finding only those.
    handled_spotify |= handed_out
    handled_deezer |= {deezer_id for (deezer_id,) in db.query(Song.deezer_id).filter(Song.spotify_id.in_(handed_out)) if deezer_id}
    if params.energy:
        handled_deezer |= _wrong_energy(db, params.energy)
    picks = _wanted_picks(db, params, plan, lookups, handled_deezer, run)
    lookups -= len(picks)
    group_picks = _group_picks(db, user.id, params, plan, lookups, hop2, handled_deezer, run) if plan.groups else []
    picks += group_picks
    if not group_picks:
        direct_budget = round(lookups * params.direct_share())
        picks += _direct_picks(db, user.id, params, plan, direct_budget, hop2, handled_deezer, run)
        picks += _graph_picks(db, user.id, params, plan, lookups - direct_budget, hop2, handled_deezer, run)
    if not picks:
        return []

    details = list(run(lambda pick: pick.deezer_song if pick.deezer_song.get("isrc") else track_details(pick.deezer_song["id"]) or {}, picks))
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
    if params.energy and tracks:
        # Remember how these songs sound, so the next list doesn't pick the wrong ones again.
        store.save_songs(db, tracks, {track_id: pick.deezer_song for track_id, pick in pick_of.items()})
        store.save_features(db, {track_id: values for track_id, values in features.items() if values})
        unknown = [track for track in tracks if (features[track["id"]] or {}).get("energy") is None]
        tracks = [track for track in tracks if sound.matches_energy(features[track["id"]], params.energy)] or unknown
    if not tracks:
        return []

    spotify_ids = [] if user.is_guest else [track["id"] for track in tracks if track["uri"]]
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

    if group_picks:  # already in order: the playlists take turns
        chosen = [
            {**track, "reason": pick.reason, "sound": _public_sound(features.get(track["id"])), "tags": sound.tags(features.get(track["id"])), "source": pick.source}
            for track in tracks
            for pick in [pick_of[track["id"]]]
        ]
        return interleave(chosen, group_key=lambda track: pick_of[track["id"]].neighbourhood, artist_key=lambda track: pick_of[track["id"]].artist_name)

    graph_top = max((pick.graph_artist.score for pick in picks if pick.graph_artist), default=0.0) or 1.0
    taste_weight = LINKED_TASTE_WEIGHT if plan.links else GRAPH_TASTE_WEIGHT
    wanted, direct, graph = [], [], []
    for track in tracks:
        pick, track_features = pick_of[track["id"]], features.get(track["id"])
        tags = sound.tags(track_features)
        matched = taste.score(track_features, plan.reference)
        taste_score = matched[0] if matched else None
        if plan.target and track_features:
            fit = sound.fit(track_features, plan.target)
            taste_score = fit if taste_score is None else VIBE_TASTE_WEIGHT * taste_score + (1 - VIBE_TASTE_WEIGHT) * fit
        if pick.source == "direct":
            score, fallback = taste_score, 0.0
            featured = pick.deezer_song["artist"]["name"].lower() != pick.artist_name.lower()
            reason = plan.direct_reason(pick.artist_name, featured)
        else:
            fallback = pick.graph_artist.score / graph_top
            score = None if taste_score is None else taste_weight * taste_score + (1 - taste_weight) * fallback
            reason = plan.reason(pick.graph_artist)
        # Songs with no sound data can't be compared, so they come after the ones that can.
        sort_key = (score is not None, score if score is not None else fallback)
        enriched = {**track, "reason": reason, "sound": _public_sound(track_features), "tags": tags, "source": pick.source}
        (wanted if pick.wanted else direct if pick.source == "direct" else graph).append((sort_key, enriched, pick))

    wanted.sort(key=lambda item: item[0], reverse=True)
    direct.sort(key=lambda item: item[0], reverse=True)
    graph.sort(key=lambda item: item[0], reverse=True)
    wanted = interleave(
        wanted, group_key=lambda item: item[2].artist_name, artist_key=lambda item: item[2].artist_name, max_per_artist=len(wanted)
    )
    direct = interleave(direct, group_key=lambda item: item[2].artist_name, artist_key=lambda item: item[2].artist_name)
    graph = interleave(graph, group_key=lambda item: item[2].neighbourhood, artist_key=lambda item: item[2].graph_artist.id)
    merged = merge_by_share(direct, graph, params.direct_share())
    return [enriched for _, enriched, _ in wanted + merged]


def next_tracks(user: User, db: Session, params: FeedParams, limit: int, restart: bool = False) -> FeedResult:
    """The next songs for this feed: never seen by this user before, best first. restart means the browser is
    starting a new list, so songs it was sent earlier but never showed come back first."""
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
        if params.tab == "for_you":
            _open_for_you[user.id] = params
        # Take songs off the front of the reserve in one step, so two quick requests never get the same song.
        reserve = _reserves.setdefault(key, [])
        handed_out = _handed_out.setdefault(key, {})
        for track_id in handled & handed_out.keys():
            del handed_out[track_id]
        returned = list(handed_out.values()) if restart else []
        skip = handled | handed_out.keys()
        if restart:
            handed_out.clear()
        reserve[:] = returned + [track for track in reserve if track["id"] not in skip]
        tracks = reserve[:limit]
        del reserve[:limit]
        handed_out.update((track["id"], track) for track in tracks)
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
            _handed_out.setdefault(key, {}).update((track["id"], track) for track in tracks)

    with _lock:
        reserve_size = len(_reserves.get(key, []))
    if reserve_size < RESERVE_LOW and not no_seeds:
        _start_refill(user.id, params)
    return FeedResult(tracks=tracks, notice=notice, exhausted=not tracks, no_seeds=no_seeds and not tracks)


def record_feedback(db: Session, user_id: int, spotify_id: str, action: str, playlist_id: str | None = None) -> None:
    """Remember that the user added or rejected a song (also counts as shown, so it never comes back)."""
    _record(db, user_id, [spotify_id])  # safe even if the song is being marked seen at the same moment
    row = db.query(UserSong).filter_by(user_id=user_id, spotify_id=spotify_id).one()
    row.feedback = action
    row.feedback_at = datetime.now(timezone.utc)
    row.playlist_id = playlist_id
    db.commit()
    if action == "added":
        _rebuild_for_you(user_id)
    else:
        song = db.get(Song, spotify_id)
        if song and song.artists:
            _drop_waiting(user_id, song.artists[0]["name"])


def _drop_waiting(user_id: int, artist_name: str) -> None:
    """Take an artist's songs out of the lists waiting to be shown. Find a vibe keeps them: the user may have asked
    for that artist by name."""
    with _lock:
        for (owner, params_key), reserve in _reserves.items():
            if owner == user_id and params_key[0] != "vibe":
                reserve[:] = [track for track in reserve if track["artists"][0]["name"].lower() != artist_name.lower()]


def _rebuild_for_you(user_id: int) -> None:
    """The user added a song: pick the open For You list's next songs again with it in mind. The old ones stay until
    the new ones are ready, so nobody waits. Other For You lists are simply picked again when they're opened."""
    with _lock:
        params = _open_for_you.get(user_id)
        if params is None:
            return
        open_key = (user_id, params.key())
        for key in [key for key in _reserves if key[0] == user_id and key[1][0] == "for_you" and key != open_key]:
            del _reserves[key]
        _outdated.add(open_key)
    _start_refill(user_id, params)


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
        while True:
            with _lock:
                replace = key in _outdated
                _outdated.discard(key)
            # A replacement starts from the user's first artists, like a new list, so what they just added leads.
            built = _build(user, db, params, _plan(user, db, params), hop2=not replace, background=True)
            with _lock:
                reserve = _reserves.setdefault(key, [])
                if replace and built:
                    reserve.clear()
                present = {track["id"] for track in reserve}
                reserve.extend(track for track in built if track["id"] not in present)
                if key not in _outdated:
                    _refilling.discard(key)  # in the same step as the check, so an add right now starts a new refill
                    return
    except Exception:
        logger.warning("Background refill failed for %s", key, exc_info=True)
    finally:
        db.close()
        with _lock:
            _refilling.discard(key)
