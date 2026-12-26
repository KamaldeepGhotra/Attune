from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import pytest

from app.engine import library
from app.models import LibrarySong, LibrarySync, Song, User

FEATURES = {"energy": 0.6, "valence": 0.7, "danceability": 0.5, "acousticness": 0.3, "tempo": 120.0, "instrumentalness": 0.0, "speechiness": 0.05}


def _track(track_id, name, artist):
    return {"id": track_id, "name": name, "artists": [{"name": artist}], "type": "track", "external_ids": {"isrc": f"I{track_id}"}}


LIKED = [_track("s1", "Heading South", "Zach Bryan"), _track("s2", "Stick Season", "Noah Kahan")]
GYM = [_track("s2", "Stick Season", "Noah Kahan"), _track("s3", "Northern Attitude - Live", "Noah Kahan")]
PLAYLISTS = [{"id": "gym", "owner": {"id": "u1"}}, {"id": "theirs", "owner": {"id": "someone"}}]


@pytest.fixture()
def user(test_db_session):
    user = User(spotify_user_id="u1", access_token="token", refresh_token="refresh")
    test_db_session.add(user)
    test_db_session.commit()
    return user


@pytest.fixture(autouse=True)
def fake_spotify():
    library.clear_memory()
    with patch("app.engine.library.get_all_saved_tracks", return_value=LIKED) as liked, patch(
        "app.engine.library.get_my_playlists", return_value=PLAYLISTS
    ), patch("app.engine.library.get_all_playlist_tracks", side_effect=lambda token, pid, pause=0: GYM) as playlist, patch(
        "app.engine.store.get_audio_features", side_effect=lambda ids: {i: FEATURES for i in ids if i != "s3"}
    ), patch("app.engine.library.time.sleep"):
        yield {"liked": liked, "playlist": playlist}
    library.clear_memory()


def test_sync_reads_liked_songs_and_owned_playlists_only(user, test_db_session, fake_spotify):
    library.sync_library(test_db_session, user)

    rows = {(row.spotify_id, row.source) for row in test_db_session.query(LibrarySong).filter_by(user_id=user.id)}
    assert rows == {("s1", "liked"), ("s2", "liked"), ("s2", "gym"), ("s3", "gym")}
    assert [call.args[1] for call in fake_spotify["playlist"].call_args_list] == ["gym"]
    sync = test_db_session.get(LibrarySync, user.id)
    assert (sync.status, sync.songs) == ("done", 3)
    assert sync.finished_at is not None
    assert test_db_session.get(Song, "s1").energy == 0.6


def test_sync_replaces_songs_the_user_removed(user, test_db_session, fake_spotify):
    library.sync_library(test_db_session, user)
    fake_spotify["liked"].return_value = LIKED[:1]
    fake_spotify["playlist"].side_effect = lambda token, pid, pause=0: []

    library.sync_library(test_db_session, user)

    assert {row.spotify_id for row in test_db_session.query(LibrarySong).filter_by(user_id=user.id)} == {"s1"}


def test_sync_marks_failed_when_spotify_refuses(user, test_db_session, fake_spotify):
    response = httpx.Response(429, request=httpx.Request("GET", "https://api.spotify.com/v1/me/tracks"))
    fake_spotify["liked"].side_effect = httpx.HTTPStatusError("busy", request=response.request, response=response)

    library.sync_library(test_db_session, user)

    assert test_db_session.get(LibrarySync, user.id).status == "failed"
    assert test_db_session.query(LibrarySong).count() == 0


def _now():
    return datetime.now(timezone.utc)


@pytest.mark.parametrize(
    ("status", "finished_ago", "stale"),
    [
        (None, None, True),
        ("done", timedelta(hours=1), False),
        ("done", timedelta(hours=25), True),
        ("failed", timedelta(minutes=10), False),
        ("failed", timedelta(hours=2), True),
        ("running", None, False),
    ],
)
def test_needs_sync(status, finished_ago, stale):
    sync = None if status is None else LibrarySync(status=status, finished_at=_now() - finished_ago if finished_ago else None)

    assert library.needs_sync(sync) is stale


def test_start_if_stale_starts_one_sync_per_user(user, test_db_session):
    with patch("app.engine.library._spawn") as spawn:
        library.start_if_stale(test_db_session, user.id)
        library.start_if_stale(test_db_session, user.id)

    assert spawn.call_count == 1


def test_snapshot_has_ids_title_keys_artist_counts_and_reference(user, test_db_session):
    library.sync_library(test_db_session, user)

    snapshot = library.snapshot(test_db_session, user.id)

    assert snapshot.synced
    assert snapshot.ids == {"s1", "s2", "s3"}
    assert ("northern attitude", "noah kahan") in snapshot.keys
    assert snapshot.saved_by_artist == {"zach bryan": 1, "noah kahan": 2}
    assert sorted(song.name for song in snapshot.reference) == ["Heading South", "Stick Season"]  # s3 has no sound data
    assert snapshot.playlists == {"gym": {"s2", "s3"}}


def test_snapshot_is_empty_before_any_sync(user, test_db_session):
    snapshot = library.snapshot(test_db_session, user.id)

    assert not snapshot.synced and not snapshot.ids


def test_status(user, test_db_session):
    assert library.status(test_db_session, user.id) == {"status": "none", "songs": 0, "finished_at": None}
    library.sync_library(test_db_session, user)

    assert library.status(test_db_session, user.id)["status"] == "done"


def test_a_failed_resync_keeps_the_previous_library(user, test_db_session, fake_spotify):
    library.sync_library(test_db_session, user)
    response = httpx.Response(429, request=httpx.Request("GET", "https://api.spotify.com/v1/me/tracks"))
    fake_spotify["liked"].side_effect = httpx.HTTPStatusError("busy", request=response.request, response=response)

    library.sync_library(test_db_session, user)

    assert library.snapshot(test_db_session, user.id).ids == {"s1", "s2", "s3"}


def _save_songs_by(db, user, artist, count, deezer_id=None, related_ids=None):
    from app.models import Artist, ArtistName

    for i in range(count):
        db.add(Song(spotify_id=f"{artist}{i}", name=f"{artist} {i}", artists=[{"name": artist}]))
        db.add(LibrarySong(user_id=user.id, spotify_id=f"{artist}{i}", source="liked"))
    if deezer_id:
        db.add(ArtistName(name_key=artist.lower(), deezer_id=deezer_id))
        db.add(Artist(deezer_id=deezer_id, name=artist, name_key=artist.lower(), related_ids=related_ids))
    db.commit()


def _finish_sync(db, user):
    db.add(LibrarySync(user_id=user.id, status="done", finished_at=_now(), last_done_at=_now()))
    db.commit()


def test_snapshot_links_are_stronger_for_artists_close_to_more_saved_songs(user, test_db_session):
    _save_songs_by(test_db_session, user, "Drake", 9, 1, [100, 101])
    _save_songs_by(test_db_session, user, "Future", 3, 2, [100])
    _save_songs_by(test_db_session, user, "Unmatched", 2)
    _finish_sync(test_db_session, user)

    snapshot = library.snapshot(test_db_session, user.id)
    links = snapshot.links_from(snapshot.saved_by_artist)

    assert set(links) == {100, 101}
    assert links[100] > links[101] > 0


def test_load_links_looks_up_artists_with_several_saved_songs(user, test_db_session):
    _save_songs_by(test_db_session, user, "Drake", 2)
    _save_songs_by(test_db_session, user, "Once", 1)
    _finish_sync(test_db_session, user)
    assert library.snapshot(test_db_session, user.id).links_from({"drake": 2}) == {}

    with patch("app.engine.store.search_artist", side_effect=lambda name: {"id": 1, "name": name, "nb_fan": 5}) as search, patch(
        "app.engine.store.related_artists", return_value=[{"id": 100, "name": "Near", "nb_fan": 5}]
    ):
        library.load_links(test_db_session, user.id, map)

    assert [call.args[0] for call in search.call_args_list] == ["Drake"]
    assert set(library.snapshot(test_db_session, user.id).links_from({"drake": 2})) == {100}


def test_sync_stores_when_each_song_was_saved(user, test_db_session, fake_spotify):
    fake_spotify["liked"].return_value = [{**LIKED[0], "added_at": "2026-11-20T10:00:00Z"}, LIKED[1]]

    library.sync_library(test_db_session, user)

    saved = {(row.spotify_id, row.source): row.added_at for row in test_db_session.query(LibrarySong)}
    assert saved[("s1", "liked")].date().isoformat() == "2026-11-20"
    assert saved[("s2", "liked")] is None


def test_saved_since_counts_only_recent_saves(user, test_db_session, fake_spotify):
    recent, old = _now() - timedelta(days=30), _now() - timedelta(days=900)
    fake_spotify["liked"].return_value = [
        {**LIKED[0], "added_at": recent.isoformat()},
        {**_track("s9", "Old one", "Lupe Fiasco"), "added_at": old.isoformat()},
    ]
    fake_spotify["playlist"].side_effect = lambda token, pid, pause=0: []
    library.sync_library(test_db_session, user)
    snapshot = library.snapshot(test_db_session, user.id)

    assert snapshot.saved_since(timedelta(days=365)) == {"zach bryan": 1}
    assert snapshot.saved_since(None) == {"zach bryan": 1, "lupe fiasco": 1}


def test_a_library_synced_before_dates_were_kept_is_synced_once_more(user, test_db_session):
    _save_songs_by(test_db_session, user, "Drake", 2)
    _finish_sync(test_db_session, user)

    with patch("app.engine.library._spawn") as spawn:
        library.start_if_stale(test_db_session, user.id)
        library._running.clear()
        library.start_if_stale(test_db_session, user.id)

    spawn.assert_called_once_with(user.id)


def test_load_links_checks_artists_against_the_users_saved_songs(user, test_db_session):
    _save_songs_by(test_db_session, user, "BK", 2)
    for song in test_db_session.query(Song):
        song.isrc = f"I-{song.spotify_id}"
    _finish_sync(test_db_session, user)

    with (
        patch("app.engine.store.search_artist", return_value={"id": 1, "name": "Bk", "nb_fan": 67}),
        patch("app.engine.store.track_by_isrc", return_value={"artist": {"id": 2, "name": "BK"}}),
        patch("app.engine.store.get_artist", return_value={"id": 2, "name": "BK", "nb_fan": 9}),
        patch("app.engine.store.related_artists", side_effect=lambda artist_id: [{"id": artist_id * 100, "name": "Near", "nb_fan": 5}]),
    ):
        library.load_links(test_db_session, user.id, map)

    assert set(library.snapshot(test_db_session, user.id).links_from({"bk": 2})) == {200}  # the right BK's list
