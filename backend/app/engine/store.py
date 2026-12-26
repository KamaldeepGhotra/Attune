"""Database cache of Deezer artists and songs' sound data, shared by all users, so repeat work is instant.

Only the calling thread touches the database; HTTP lookups run through map_fn (a thread pool's map).
"""

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import Artist, ArtistName, Song
from app.sources.deezer import DeezerUnavailable, get_artist, related_artists, search_artist, track_by_isrc
from app.sources.reccobeats import FEATURE_KEYS, get_audio_features

MapFn = Callable[[Callable, Iterable], Iterable]
RELATED_MAX_AGE = timedelta(days=30)
ARTIST_CHECK_SONGS = 3  # saved songs looked up to check that a name led to the right artist
WELL_FOLLOWED = 100_000  # with this many fans the match stands: Deezer also has stray duplicate pages of famous artists
FEATURES_RETRY_AFTER = timedelta(days=7)

# Names Deezer has no exact match for, remembered for this process so they aren't searched again.
_unknown_names: set[str] = set()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age(timestamp: datetime) -> timedelta:
    if timestamp.tzinfo is None:  # SQLite drops the timezone
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return _now() - timestamp


def insert_for(db: Session):
    """INSERT … ON CONFLICT for whichever database is in use (Postgres in the app, SQLite in tests)."""
    return postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert


def upsert(db: Session, model, rows: list[dict], key: str) -> None:
    """Insert rows, or update them if they exist. Safe when another thread writes the same rows at once,
    and never overwrites a known value with an empty one."""
    unique = list({row[key]: row for row in rows}.values())
    if not unique:
        return
    statement = insert_for(db)(model).values(unique)
    updates = {column: func.coalesce(statement.excluded[column], getattr(model, column)) for column in unique[0] if column != key}
    db.execute(statement.on_conflict_do_update(index_elements=[key], set_=updates))


def _upsert_artists(db: Session, artists: list[dict]) -> dict[int, Artist]:
    now = _now()
    rows = [{"deezer_id": a["id"], "name": a["name"], "name_key": a["name"].lower(), "nb_fan": a.get("nb_fan", 0), "fetched_at": now} for a in artists]
    upsert(db, Artist, rows, "deezer_id")
    ids = [row["deezer_id"] for row in rows]
    return {artist.deezer_id: artist for artist in db.query(Artist).filter(Artist.deezer_id.in_(ids)).populate_existing()} if ids else {}


def _search(name: str) -> dict | None | DeezerUnavailable:
    try:
        return search_artist(name)
    except DeezerUnavailable as error:
        return error


def artists_by_names(db: Session, names: list[str], map_fn: MapFn) -> dict[str, Artist]:
    """Resolve artist names to Deezer artists. Names Deezer doesn't know (or can't be reached for) are left out."""
    found: dict[str, Artist] = {}
    to_search = []
    for name in names:
        known = db.get(ArtistName, name.lower())
        artist = db.get(Artist, known.deezer_id) if known else None
        if artist:
            found[name] = artist
        elif name.lower() not in _unknown_names:
            to_search.append(name)

    results = list(zip(to_search, map_fn(_search, to_search)))
    matches = [(name, data) for name, data in results if isinstance(data, dict)]
    for name, data in results:
        if data is None:  # a real "no such artist"; a failed request is simply tried again next time
            _unknown_names.add(name.lower())
    saved = _upsert_artists(db, [data for _, data in matches])
    upsert(db, ArtistName, [{"name_key": name.lower(), "deezer_id": data["id"]} for name, data in matches], "name_key")
    for name, data in matches:
        found[name] = saved[data["id"]]
    db.commit()
    return found


def check_artists(db: Session, isrcs: dict[str, list[str]], map_fn: MapFn) -> None:
    """Correct names that led to another artist of the same name (Deezer has two called BK), once per name.
    isrcs: lowercased artist name -> industry IDs of saved songs they lead."""
    unchecked = [
        known
        for known in db.query(ArtistName)
        .join(Artist, Artist.deezer_id == ArtistName.deezer_id)
        .filter(ArtistName.checked_at.is_(None), ArtistName.name_key.in_(isrcs), Artist.nb_fan < WELL_FOLLOWED)
        if isrcs[known.name_key]
    ]

    def look_up(item: tuple[str, int]) -> tuple[bool, int | None]:
        """(whether Deezer knew any of the songs, the right artist's ID if it isn't the current one)."""
        name_key, current_id = item
        answered, other = False, None
        for isrc in isrcs[name_key][:ARTIST_CHECK_SONGS]:
            track = track_by_isrc(isrc)
            if not track:
                continue
            answered = True
            if current_id in {track["artist"]["id"], *(artist["id"] for artist in track.get("contributors", []))}:
                return True, None
            if other is None and track["artist"]["name"].lower() == name_key:
                other = track["artist"]["id"]
        return answered, other

    for known, (answered, other) in zip(unchecked, list(map_fn(look_up, [(known.name_key, known.deezer_id) for known in unchecked]))):
        if other:
            artist = get_artist(other)
            if artist is None:
                continue  # Deezer is busy: try again next time
            _upsert_artists(db, [artist])
            known.deezer_id = other
        if answered:
            known.checked_at = _now()
    db.commit()


def related_for(db: Session, artists: list[Artist], map_fn: MapFn) -> dict[int, list[Artist]]:
    """Each artist's "fans also like" artists, refreshed from Deezer when older than 30 days."""
    stale = [a for a in artists if not a.related_ids or not a.related_fetched_at or _age(a.related_fetched_at) > RELATED_MAX_AGE]
    fetched = list(zip(stale, map_fn(related_artists, [a.deezer_id for a in stale])))
    _upsert_artists(db, [data for _, related in fetched for data in related])
    for artist, related in fetched:
        artist.related_ids = [data["id"] for data in related]
        artist.related_fetched_at = _now()
    db.commit()

    all_ids = {related_id for artist in artists for related_id in (artist.related_ids or [])}
    by_id = {row.deezer_id: row for row in db.query(Artist).filter(Artist.deezer_id.in_(all_ids))} if all_ids else {}
    return {artist.deezer_id: [by_id[i] for i in (artist.related_ids or []) if i in by_id] for artist in artists}


def save_songs(db: Session, tracks: list[dict], deezer_info: dict[str, dict] | None = None) -> list[Song]:
    """Upsert Spotify tracks into the shared songs table (keeping any sound data already known), in input order.
    deezer_info is keyed by Spotify ID."""
    rows = []
    for track in tracks:
        images = track.get("album", {}).get("images") or []
        info = (deezer_info or {}).get(track["id"]) or {}
        rows.append(
            {
                "spotify_id": track["id"],
                "name": track["name"],
                "artists": [{"name": a["name"], "id": a.get("id")} for a in track.get("artists", [])],
                "image_url": images[0]["url"] if images else None,
                "spotify_url": track.get("external_urls", {}).get("spotify"),
                "uri": track.get("uri"),
                "isrc": track.get("external_ids", {}).get("isrc"),
                "explicit": bool(track.get("explicit", False)),
                "deezer_id": info.get("id"),
                "deezer_rank": info.get("rank"),
                "deezer_artist_id": info.get("artist", {}).get("id"),
            }
        )
    upsert(db, Song, rows, "spotify_id")
    db.commit()
    ids = list({row["spotify_id"] for row in rows})
    by_id = {song.spotify_id: song for song in db.query(Song).filter(Song.spotify_id.in_(ids)).populate_existing()} if ids else {}
    return [by_id[track["id"]] for track in tracks]


def fill_features(db: Session, songs: list[Song]) -> None:
    """Look up sound data for songs not checked yet (or checked over a week ago and still unknown)."""
    needed = [
        song
        for song in songs
        if song.features_checked_at is None or (song.energy is None and _age(song.features_checked_at) > FEATURES_RETRY_AFTER)
    ]
    if not needed:
        return
    features = get_audio_features([song.spotify_id for song in needed])
    for song in needed:
        for key, value in features.get(song.spotify_id, {}).items():
            if key in FEATURE_KEYS:
                setattr(song, key, value)
        song.features_checked_at = _now()
    db.commit()


def save_features(db: Session, features: dict[str, dict]) -> None:
    """Store sound data already in hand (from the ISRC lookup), so it's never looked up again."""
    for spotify_id, values in features.items():
        song = db.get(Song, spotify_id)
        if song is None:
            continue
        for key in FEATURE_KEYS:
            setattr(song, key, values.get(key))
        song.features_checked_at = _now()
    db.commit()


def features_of(song: Song) -> dict | None:
    if song.energy is None:
        return None
    return {key: getattr(song, key) for key in FEATURE_KEYS}
