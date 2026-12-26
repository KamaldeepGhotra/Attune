from contextlib import ExitStack
from unittest.mock import patch

import pytest

from app.engine import feed, library
from app.engine.feed import FeedParams, next_tracks
from app.llm.client import VibeReading
from app.models import User, UserSong

DEEZER_IDS = {"Zach Bryan": 1, "Noah Kahan": 2, "Diljit Dosanjh": 3}
RELATED = {
    1: [
        {"id": 10, "name": "Sam Barber", "nb_fan": 12_676},
        {"id": 11, "name": "Wyatt Flores", "nb_fan": 3_038},
        {"id": 12, "name": "Big Star", "nb_fan": 900_000},
    ],
    2: [{"id": 10, "name": "Sam Barber", "nb_fan": 12_676}, {"id": 13, "name": "Dom Ellis", "nb_fan": 258}],
    3: [{"id": 14, "name": "Karan Aujla", "nb_fan": 50_000}],
}
NAMES = {1: "Zach Bryan", 2: "Noah Kahan", 3: "Diljit Dosanjh", 10: "Sam Barber", 11: "Wyatt Flores", 12: "Big Star", 13: "Dom Ellis", 14: "Karan Aujla", 50: "Tyler Childers"}
FEATURES = {"energy": 0.6, "valence": 0.7, "danceability": 0.5, "acousticness": 0.3, "tempo": 120.0, "instrumentalness": 0.0, "speechiness": 0.05}


class SyncExecutor:
    def map(self, function, items):
        return list(map(function, items))


def _top_songs(artist_id, limit=50):
    name = NAMES[artist_id]
    return [
        {
            "id": artist_id * 100 + i,
            "title": f"{name} {i}",
            "rank": 600_000 - i * 100_000,
            "artist": {"id": artist_id, "name": name},
            "album": {"cover_big": "https://img"},
            "preview": "https://cdn/preview.mp3",
        }
        for i in range(6)
    ]


def _track_details(deezer_id):
    return {"id": deezer_id, "isrc": f"I{deezer_id}", "release_date": "2024-05-01"}


def _lookup_by_isrc(isrcs):
    return {isrc: {"spotify_id": f"sp-{isrc[1:]}", "features": FEATURES} for isrc in isrcs}


def _song_id(artist_id, index):
    return f"sp-{artist_id * 100 + index}"


def _forbidden_search(*args, **kwargs):
    raise AssertionError("building a feed must never use Spotify search")


@pytest.fixture(autouse=True)
def fake_world():
    feed.set_executor(SyncExecutor())
    feed.clear_memory()
    library.clear_memory()
    patches = {
        "app.engine.seeds.get_top_artists": lambda token, time_range, limit: [
            {"name": "Zach Bryan"},
            {"name": "Noah Kahan"},
            {"name": "Olivia Dean"},
        ],
        "app.engine.feed.get_top_tracks": lambda token, limit=20, time_range="short_term": [],
        "app.engine.store.search_artist": lambda name: (
            {"id": DEEZER_IDS[name], "name": name, "nb_fan": 100_000} if name in DEEZER_IDS else None
        ),
        "app.engine.store.related_artists": lambda artist_id: RELATED.get(artist_id, []),
        "app.engine.feed.top_songs": _top_songs,
        "app.engine.feed.track_details": _track_details,
        "app.engine.feed.lookup_by_isrc": _lookup_by_isrc,
        "app.spotify.client.search_tracks": _forbidden_search,
        "app.engine.feed.library_contains": lambda token, ids: [False] * len(ids),
        "app.engine.store.get_audio_features": lambda ids: {spotify_id: FEATURES for spotify_id in ids},
        "app.engine.feed._start_refill": lambda user_id, params: None,
        "app.engine.library._spawn": lambda user_id: None,
    }
    with ExitStack() as stack:
        mocks = {target: stack.enter_context(patch(target, side_effect=fn)) for target, fn in patches.items()}
        yield mocks
    feed.clear_memory()


@pytest.fixture()
def user(test_db_session):
    user = User(spotify_user_id="u1", access_token="token", refresh_token="refresh")
    test_db_session.add(user)
    test_db_session.commit()
    return user


def _ids(result):
    return [track["id"] for track in result.tracks]


def test_next_tracks_returns_unseen_tracks_with_reason_sound_and_tags(user, test_db_session):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    assert result.tracks
    assert not result.exhausted
    first = result.tracks[0]
    assert first["source"] == "direct"
    assert first["reason"] == "More from Zach Bryan, who you play a lot"
    assert first["sound"]["energy"] == 0.6
    assert first["tags"] == ["Upbeat", "120 BPM"]
    graph = next(track for track in result.tracks if track["source"] == "graph")
    assert graph["reason"].startswith("Fans of ")  # no taste reference yet: the top-songs mock is empty
    assert test_db_session.query(UserSong).filter_by(user_id=user.id).count() == 0  # handed out isn't seen


def test_next_tracks_never_repeats_a_shown_song(user, test_db_session):
    first = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=4)
    feed.mark_seen(test_db_session, user.id, _ids(first))
    feed.clear_memory()
    second = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=4)

    assert second.tracks
    assert not set(_ids(first)) & set(_ids(second))


def test_graph_songs_never_come_from_the_users_own_artists(user, test_db_session):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    graph_artists = {track["artists"][0]["name"] for track in result.tracks if track["source"] == "graph"}
    direct_artists = {track["artists"][0]["name"] for track in result.tracks if track["source"] == "direct"}
    assert graph_artists and not graph_artists & {"Zach Bryan", "Noah Kahan", "Olivia Dean"}
    assert direct_artists <= {"Zach Bryan", "Noah Kahan", "Olivia Dean"}


def test_next_tracks_skips_each_artists_top_hits_at_mix(user, test_db_session):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    assert _song_id(10, 0) not in _ids(result)
    assert _song_id(10, 1) not in _ids(result)
    assert _song_id(10, 2) in _ids(result)


def test_next_tracks_skips_saved_songs(user, test_db_session, fake_world):
    fake_world["app.engine.feed.library_contains"].side_effect = lambda token, ids: [i == _song_id(10, 2) for i in ids]

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    assert _song_id(10, 2) not in _ids(result)


def test_next_tracks_caps_two_songs_per_artist(user, test_db_session):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    artists = [track["artists"][0]["name"] for track in result.tracks]
    assert max(artists.count(name) for name in set(artists)) <= 2


def test_next_tracks_reports_exhausted_when_nothing_new(user, test_db_session, fake_world):
    fake_world["app.engine.feed.top_songs"].side_effect = lambda artist_id, limit=50: []

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    assert result.tracks == []
    assert result.exhausted


def test_next_tracks_survives_reccobeats_down(user, test_db_session, fake_world):
    fake_world["app.engine.feed.lookup_by_isrc"].side_effect = lambda isrcs: {}

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    assert result.tracks
    assert all(track["sound"] is None and track["tags"] == [] for track in result.tracks)


def test_hidden_gems_ranks_small_artists_above_big_ones(user, test_db_session):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="hidden"), limit=20)

    artists = [track["artists"][0]["name"] for track in result.tracks]
    assert "Big Star" not in artists[:4]


def test_playlist_tab_uses_playlist_artists_and_fit_reason(user, test_db_session):
    playlist_tracks = [
        {"id": "p1", "name": "Heading South", "artists": [{"name": "Zach Bryan"}]},
        {"id": "p2", "name": "Stick Season", "artists": [{"name": "Noah Kahan"}]},
    ]
    with patch("app.engine.feed.get_playlist_tracks", return_value=playlist_tracks), patch(
        "app.engine.feed.get_playlist_name", return_value="Gym"
    ):
        result = next_tracks(user, test_db_session, FeedParams(tab="playlist", playlist_id="pl1"), limit=10)

    assert result.tracks[0]["reason"] == "More from Zach Bryan, who's in Gym"
    graph = next(track for track in result.tracks if track["source"] == "graph")
    assert graph["reason"].startswith("Fans of ")


def test_vibe_tab_uses_the_described_artists(user, test_db_session):
    reading = VibeReading(artists=["Diljit Dosanjh"], energy=0.8, valence=0.8, danceability=0.8, acousticness=0.1, tempo=120)
    with patch("app.engine.feed.read_vibe", return_value=reading):
        result = next_tracks(user, test_db_session, FeedParams(tab="vibe", vibe="Punjabi wedding"), limit=10)

    first = result.tracks[0]
    assert first["artists"][0]["name"] == "Diljit Dosanjh"
    assert first["reason"] == "More from Diljit Dosanjh · matches your vibe"
    graph = [track for track in result.tracks if track["source"] == "graph"]
    assert graph[0]["artists"][0]["name"] == "Karan Aujla"
    assert graph[0]["reason"].startswith("Matches your vibe")


def test_vibe_tab_falls_back_with_notice_when_gemini_fails(user, test_db_session):
    with patch("app.engine.feed.read_vibe", side_effect=RuntimeError("gemini down")):
        result = next_tracks(user, test_db_session, FeedParams(tab="vibe", vibe="late night drive", mood="chill"), limit=10)

    assert result.tracks
    assert result.notice == "Couldn't read your description right now — showing your chips and taste instead"


def test_vibe_chips_only_do_not_call_gemini(user, test_db_session):
    with patch("app.engine.feed.read_vibe") as mock_read_vibe:
        result = next_tracks(user, test_db_session, FeedParams(tab="vibe", mood="chill"), limit=10)

    mock_read_vibe.assert_not_called()
    assert result.tracks


def test_for_you_gives_every_top_artist_a_turn(user, test_db_session, fake_world):
    crowd = [{"id": 100 + i, "name": f"Country {i}", "nb_fan": 5_000} for i in range(14)]
    related = {1: crowd, 2: crowd, 4: [{"id": 15, "name": "Mustard", "nb_fan": 150_000}]}
    names = {**NAMES, 4: "Drake", 15: "Mustard", **{artist["id"]: artist["name"] for artist in crowd}}
    fake_world["app.engine.seeds.get_top_artists"].side_effect = lambda token, time_range, limit: [
        {"name": "Zach Bryan"},
        {"name": "Noah Kahan"},
        {"name": "Olivia Dean"},
        {"name": "Drake"},
    ]
    fake_world["app.engine.store.search_artist"].side_effect = lambda name: (
        {"id": {**DEEZER_IDS, "Drake": 4}[name], "name": name, "nb_fan": 100_000}
        if name in {**DEEZER_IDS, "Drake": 4}
        else None
    )
    fake_world["app.engine.store.related_artists"].side_effect = lambda artist_id: related.get(artist_id, [])
    fake_world["app.engine.feed.top_songs"].side_effect = lambda artist_id, limit=50: [
        {"id": artist_id * 100 + i, "title": f"{names[artist_id]} {i}", "rank": 600_000 - i * 100_000, "artist": {"id": artist_id, "name": names[artist_id]}, "album": {}}
        for i in range(6)
    ]

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    assert "Mustard" in [track["artists"][0]["name"] for track in result.tracks if track["source"] == "graph"][:4]


def test_no_seeds_is_reported_separately_from_exhausted(user, test_db_session, fake_world):
    fake_world["app.engine.seeds.get_top_artists"].side_effect = lambda token, time_range, limit: []
    with patch("app.engine.seeds.get_recently_played_tracks", return_value=[]), patch(
        "app.engine.seeds.get_saved_tracks", return_value=[]
    ), patch("app.engine.seeds.get_my_playlists", return_value=[]):
        result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    assert result.tracks == []
    assert result.no_seeds


def test_songs_added_to_the_reserve_during_a_build_are_kept(user, test_db_session):
    params = FeedParams(tab="for_you")
    key = (user.id, params.key())
    real_build = feed._build
    late_arrival = {"id": "late", "name": "Late", "artists": [{"name": "Someone"}]}

    def build_while_refill_lands(*args, **kwargs):
        feed._reserves.setdefault(key, []).append(late_arrival)
        return real_build(*args, **kwargs)

    with patch("app.engine.feed._build", side_effect=build_while_refill_lands):
        next_tracks(user, test_db_session, params, limit=2)

    assert late_arrival in feed._reserves[key]


def test_reserve_songs_are_handed_out_once(user, test_db_session):
    params = FeedParams(tab="for_you")
    feed._reserves[(user.id, params.key())] = [{"id": "r1", "name": "R1", "artists": []}, {"id": "r2", "name": "R2", "artists": []}]

    first = next_tracks(user, test_db_session, params, limit=1)
    second = next_tracks(user, test_db_session, params, limit=1)

    assert _ids(first) == ["r1"]
    assert _ids(second) == ["r2"]


def test_tracks_are_built_from_deezer_data(user, test_db_session):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    first = result.tracks[0]
    assert first["album"]["images"][0]["url"] == "https://img"
    assert first["uri"] == f"spotify:track:{first['id']}"
    assert first["external_urls"]["spotify"] == f"https://open.spotify.com/track/{first['id']}"
    assert first["external_ids"]["isrc"].startswith("I")


def test_songs_reccobeats_cannot_map_still_show_without_a_spotify_id(user, test_db_session, fake_world):
    fake_world["app.engine.feed.lookup_by_isrc"].side_effect = lambda isrcs: {}

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    first = result.tracks[0]
    assert first["id"].startswith("dz:")
    assert first["uri"] is None
    assert "spotify" not in first["external_urls"]


def test_a_rate_limited_saved_check_does_not_fail_the_page(user, test_db_session, fake_world):
    import httpx

    request = httpx.Request("GET", "https://api.spotify.com/v1/me/library/contains")
    fake_world["app.engine.feed.library_contains"].side_effect = httpx.HTTPStatusError(
        "busy", request=request, response=httpx.Response(429, request=request)
    )

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10)

    assert result.tracks


def _sync_library(db, user, songs, saved_days_ago=None):
    """Store a finished library sync with these (spotify_id, name, artist, features) songs."""
    from datetime import datetime, timedelta, timezone

    from app.models import LibrarySong, LibrarySync, Song

    saved = datetime.now(timezone.utc) - timedelta(days=saved_days_ago) if saved_days_ago is not None else None
    for spotify_id, name, artist, features in songs:
        db.add(Song(spotify_id=spotify_id, name=name, artists=[{"name": artist}], **(features or {})))
        db.add(LibrarySong(user_id=user.id, spotify_id=spotify_id, source="liked", added_at=saved))
    now = datetime.now(timezone.utc)
    db.merge(LibrarySync(user_id=user.id, status="done", songs=len(songs), finished_at=now, last_done_at=now))
    db.commit()


def test_library_songs_never_appear_by_id_or_by_title(user, test_db_session):
    _sync_library(
        test_db_session,
        user,
        [(_song_id(10, 2), "Sam Barber 2", "Sam Barber", FEATURES), ("other-id", "Zach Bryan 3 - Remastered", "Zach Bryan", FEATURES)],
    )

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    names = [track["name"] for track in result.tracks]
    assert result.tracks
    assert "Sam Barber 2" not in names
    assert "Zach Bryan 3" not in names


def test_library_artists_with_several_saved_songs_are_direct_not_graph(user, test_db_session, fake_world):
    fake_world["app.engine.store.search_artist"].side_effect = lambda name: (
        {"id": ids[name], "name": name, "nb_fan": 100_000} if name in (ids := {**DEEZER_IDS, "Wyatt Flores": 11}) else None
    )
    _sync_library(test_db_session, user, [(f"w{i}", f"Old {i}", "Wyatt Flores", FEATURES) for i in range(3)])

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar"), limit=20)

    wyatt = [track for track in result.tracks if track["artists"][0]["name"] == "Wyatt Flores"]
    assert wyatt and all(track["source"] == "direct" for track in wyatt)
    assert wyatt[0]["reason"] == "More from Wyatt Flores · 3 of their songs are saved"


@pytest.mark.parametrize(("discovery", "mostly"), [("familiar", "direct"), ("hidden", "graph")])
def test_discovery_level_sets_the_mix_of_known_and_new_artists(user, test_db_session, discovery, mostly):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery=discovery), limit=5)

    sources = [track["source"] for track in result.tracks]
    assert len(sources) == 5
    assert sources.count(mostly) >= 3


def test_songs_that_sound_like_the_library_rank_first(user, test_db_session, fake_world):
    quiet = {"energy": 0.1, "valence": 0.2, "danceability": 0.2, "acousticness": 0.95, "tempo": 70.0, "instrumentalness": 0.0, "speechiness": 0.03}
    _sync_library(test_db_session, user, [(f"lib{i}", f"Quiet {i}", "Someone", quiet) for i in range(3)])
    fake_world["app.engine.feed.lookup_by_isrc"].side_effect = lambda isrcs: {
        isrc: {"spotify_id": f"sp-{isrc[1:]}", "features": quiet if isrc.startswith("I11") else FEATURES} for isrc in isrcs
    }

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="hidden"), limit=20)

    graph = [track for track in result.tracks if track["source"] == "graph"]
    assert graph[0]["artists"][0]["name"] == "Wyatt Flores"  # Deezer id 11: sounds like the library
    assert graph[0]["reason"].startswith("Fans of ")  # never "Sounds like": the sound match is too weak to claim it


def test_reserves_are_dropped_when_a_library_sync_finishes(user, test_db_session):
    params = FeedParams(tab="for_you")
    next_tracks(user, test_db_session, params, limit=1)
    feed._reserves[(user.id, params.key())] = [{"id": "stale", "name": "Stale", "artists": []}]
    _sync_library(test_db_session, user, [("lib1", "Quiet", "Someone", FEATURES)])

    result = next_tracks(user, test_db_session, params, limit=1)

    assert _ids(result) != ["stale"]


def test_a_feed_request_starts_the_library_sync(user, test_db_session, fake_world):
    next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=1)

    fake_world["app.engine.library._spawn"].assert_called_once_with(user.id)


def test_for_you_direct_artists_alternate_top_and_most_saved():
    snapshot = library.Snapshot(
        synced=True,
        saved_by_artist={"drake": 179, "kanye west": 72, "j. cole": 64, "zach bryan": 3, "once": 1},
        artist_names={"drake": "Drake", "kanye west": "Kanye West", "j. cole": "J. Cole", "zach bryan": "Zach Bryan"},
    )
    top = [feed.seeds.Seed("Zach Bryan", 1.5), feed.seeds.Seed("Drake", 1.2), feed.seeds.Seed("Noah Kahan", 0.4)]

    direct = feed._for_you_direct(top, snapshot.saved_by_artist, snapshot.artist_names)

    assert [seed.name for seed in direct] == ["Zach Bryan", "Drake", "Kanye West", "Noah Kahan", "J. Cole"]
    assert direct[0].weight > direct[-1].weight


def test_a_song_where_the_users_artist_is_featured_says_with(user, test_db_session, fake_world):
    fake_world["app.engine.feed.top_songs"].side_effect = lambda artist_id, limit=50: [
        {**song, "artist": {"id": 99, "name": "Someone Else"}} if artist_id == 1 else song for song in _top_songs(artist_id)
    ]

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    featured = [track for track in result.tracks if track["artists"][0]["name"] == "Someone Else"]
    assert featured and featured[0]["reason"] == "With Zach Bryan, who you play a lot"


def test_restarting_a_feed_brings_back_songs_that_were_never_seen(user, test_db_session):
    params = FeedParams(tab="for_you")
    first = _ids(next_tracks(user, test_db_session, params, limit=4))
    feed.mark_seen(test_db_session, user.id, first[:2])

    again = _ids(next_tracks(user, test_db_session, params, limit=4, restart=True))

    assert again[:2] == first[2:]
    assert not set(first[:2]) & set(again)


def test_unseen_songs_do_not_repeat_or_block_new_ones_while_the_list_is_open(user, test_db_session):
    params = FeedParams(tab="for_you")
    handed_out = []
    for _ in range(3):
        handed_out += _ids(next_tracks(user, test_db_session, params, limit=5))
        with feed._lock:
            feed._reserves.clear()  # force a new build, which must look past the songs already on screen

    assert len(handed_out) == 15
    assert len(set(handed_out)) == 15


def test_feedback_works_whether_or_not_the_song_was_marked_seen(user, test_db_session):
    feed.mark_seen(test_db_session, user.id, ["a"])
    feed.record_feedback(test_db_session, user.id, "a", "added", "p1")
    feed.record_feedback(test_db_session, user.id, "b", "rejected")

    rows = {row.spotify_id: row.feedback for row in test_db_session.query(UserSong).filter_by(user_id=user.id)}
    assert rows == {"a": "added", "b": "rejected"}


def _link(db, name, deezer_id, related_ids):
    """Cache a library artist's "fans also like" list, as the library sync does."""
    from app.models import Artist, ArtistName

    db.add(ArtistName(name_key=name.lower(), deezer_id=deezer_id))
    db.add(Artist(deezer_id=deezer_id, name=name, name_key=name.lower(), related_ids=related_ids))
    db.commit()


def test_new_artists_close_to_the_library_come_first(user, test_db_session):
    # Sam Barber is linked to two top artists, Wyatt Flores to one, but fans of a much-saved artist like Wyatt.
    _sync_library(test_db_session, user, [(f"t{i}", f"Old {i}", "Tyler Childers", FEATURES) for i in range(30)])
    _link(test_db_session, "Tyler Childers", 50, [11])

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    graph = [track["artists"][0]["name"] for track in result.tracks if track["source"] == "graph"]
    assert graph[0] == "Wyatt Flores"


@pytest.mark.parametrize(("source", "expected"), [("new", {"graph"}), ("known", {"direct"}), ("both", {"graph", "direct"})])
@pytest.mark.parametrize("discovery", ["familiar", "mix", "hidden"])
def test_source_limits_the_feed_to_new_or_known_artists(user, test_db_session, source, expected, discovery):
    result = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery=discovery, source=source), limit=20)

    assert {track["source"] for track in result.tracks} == expected


def _vibe(user, db, limit=10, source="both", **reading):
    values = {"artists": [], "energy": 0.5, "valence": 0.5, "danceability": 0.5, "acousticness": 0.5, "tempo": 100, **reading}
    with patch("app.engine.feed.read_vibe", return_value=VibeReading(**values)):
        return next_tracks(user, db, FeedParams(tab="vibe", vibe="a vibe", source=source), limit=limit).tracks


@pytest.mark.parametrize("source", ["both", "new", "known"])
def test_songs_by_an_artist_the_user_asks_for_lead_whatever_show_says(user, test_db_session, source):
    tracks = _vibe(user, test_db_session, source=source, artists=["Diljit Dosanjh", "Noah Kahan"], wanted_artists=["Diljit Dosanjh"])

    # All 4 songs past the 2 biggest hits, not the usual 2 per artist.
    assert [track["artists"][0]["name"] for track in tracks[:4]] == ["Diljit Dosanjh"] * 4
    assert tracks[0]["reason"] == "More from Diljit Dosanjh · matches your vibe"
    assert len({track["id"] for track in tracks}) == len(tracks) > 4


def test_asking_for_deep_cuts_starts_from_the_least_popular_songs(user, test_db_session, monkeypatch):
    monkeypatch.setattr(feed, "COLD_SONG_LOOKUPS", 3)

    tracks = _vibe(user, test_db_session, limit=3, wanted_artists=["Diljit Dosanjh"], deep_cuts=True)

    assert {track["name"] for track in tracks} == {"Diljit Dosanjh 5", "Diljit Dosanjh 4", "Diljit Dosanjh 3"}


def test_new_artists_in_a_vibe_include_suggested_artists_the_user_does_not_know(user, test_db_session):
    tracks = _vibe(user, test_db_session, limit=20, source="new", artists=["Diljit Dosanjh", "Noah Kahan"])

    names = {track["artists"][0]["name"] for track in tracks}
    assert "Diljit Dosanjh" in names
    assert not names & {"Zach Bryan", "Noah Kahan", "Olivia Dean"}


def test_known_artists_in_a_vibe_leave_out_suggested_artists_the_user_does_not_know(user, test_db_session):
    tracks = _vibe(user, test_db_session, limit=20, source="known", artists=["Diljit Dosanjh", "Noah Kahan"])

    names = {track["artists"][0]["name"] for track in tracks}
    assert "Noah Kahan" in names
    assert "Diljit Dosanjh" not in names


def test_period_decides_which_saves_steer_new_artists(user, test_db_session):
    # Years ago: Tyler Childers and Colter Wall, whose fans like Wyatt Flores. Lately: Zeds, whose fans like Sam Barber.
    _sync_library(test_db_session, user, [(f"older{i}", f"Older {i}", "Colter Wall", FEATURES) for i in range(30)], saved_days_ago=2000)
    _link(test_db_session, "Colter Wall", 52, [11])
    _sync_library(test_db_session, user, [(f"old{i}", f"Old {i}", "Tyler Childers", FEATURES) for i in range(30)], saved_days_ago=2000)
    _sync_library(test_db_session, user, [(f"new{i}", f"New {i}", "Zeds", FEATURES) for i in range(5)], saved_days_ago=20)
    _link(test_db_session, "Tyler Childers", 50, [11])
    _link(test_db_session, "Zeds", 51, [10])

    def first_new_artist(period):
        feed.clear_memory()
        tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", period=period, source="new"), limit=3).tracks
        return tracks[0]["artists"][0]["name"]

    assert first_new_artist("year") == "Sam Barber"
    assert first_new_artist("all") == "Wyatt Flores"


def test_old_favourites_are_only_suggested_for_all_time(user, test_db_session):
    _sync_library(test_db_session, user, [(f"old{i}", f"Old {i}", "Tyler Childers", FEATURES) for i in range(30)], saved_days_ago=2000)
    _sync_library(test_db_session, user, [("new", "New", "Zeds", FEATURES)], saved_days_ago=20)
    _link(test_db_session, "Tyler Childers", 50, [])

    def artists(period):
        feed.clear_memory()
        tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", period=period, source="known"), limit=20).tracks
        return {track["artists"][0]["name"] for track in tracks}

    assert "Tyler Childers" not in artists("year")
    assert "Tyler Childers" in artists("all")


def test_sides_of_taste_take_turns():
    seed = feed.seeds.Seed
    artists = [seed("Drake", 1), seed("Future", 0.7), seed("Gunna", 0.6), seed("Shubh", 0.5), seed("Karan Aujla", 0.4), seed("Zach Bryan", 0.3)]
    related = {
        "drake": {1, 2, 3, 4}, "future": {1, 2, 3, 5}, "gunna": {2, 3, 5, 6},
        "shubh": {20, 21, 22}, "karan aujla": {20, 21, 23},
    }

    turns = feed._take_turns(artists, related)

    assert [artist.name for artist in turns] == ["Drake", "Shubh", "Zach Bryan", "Future", "Karan Aujla", "Gunna"]
    assert [artist.weight for artist in turns] == sorted((artist.weight for artist in turns), reverse=True)


def test_ignored_songs_count_per_artist_until_one_is_added(user, test_db_session):
    from app.models import Song

    for i, artist_id in enumerate([10, 10, 11, 11]):
        test_db_session.add(Song(spotify_id=f"s{i}", name=f"S{i}", artists=[], deezer_artist_id=artist_id))
    test_db_session.commit()
    feed.mark_seen(test_db_session, user.id, ["s0", "s1", "s2"])
    feed.record_feedback(test_db_session, user.id, "s3", "added")

    assert feed._ignored_by_artist(test_db_session, user.id) == {10: 2}


def test_leftover_songs_far_down_an_artists_list_are_not_suggested():
    songs = [{"id": i, "title": f"Song {i}", "rank": 1000 - i, "artist": {"name": "X"}} for i in range(50)]
    shown = set(range(20))

    assert feed._fresh_songs(songs, "mix", shown, library.Snapshot(), depth=feed.ARTIST_DEPTH["mix"]) == []
    assert feed._fresh_songs(songs, "mix", set(), library.Snapshot(), depth=feed.ARTIST_DEPTH["mix"])[0]["id"] == 2


def _some_guest_spots(artist_id, limit=50):
    """The artist's songs, where the more popular half are other people's songs they're only featured on."""
    return [{**song, "artist": {"id": 99, "name": "Someone Else"}} if i < 4 else song for i, song in enumerate(_top_songs(artist_id))]


def test_new_artists_are_only_suggested_with_their_own_songs(user, test_db_session, fake_world):
    fake_world["app.engine.feed.top_songs"].side_effect = _some_guest_spots

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar", source="new"), limit=20).tracks

    assert tracks and "Someone Else" not in {track["artists"][0]["name"] for track in tracks}


def test_known_artists_own_songs_come_before_their_guest_spots(user, test_db_session, fake_world):
    fake_world["app.engine.feed.top_songs"].side_effect = _some_guest_spots

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar", source="known"), limit=4).tracks

    assert {track["artists"][0]["name"] for track in tracks} == {"Zach Bryan", "Noah Kahan"}


def _song_by(db, song_id, artist):
    from app.models import Song

    db.add(Song(spotify_id=song_id, name=f"Song {song_id}", artists=[{"name": artist}]))
    db.commit()


def _first_artists(user, db, source, limit=2):
    tracks = next_tracks(user, db, FeedParams(tab="for_you", source=source), limit=limit).tracks
    return {track["artists"][0]["name"] for track in tracks}


def test_a_rejected_new_artist_stays_down_after_a_restart(user, test_db_session):
    assert "Sam Barber" in _first_artists(user, test_db_session, "new")
    _song_by(test_db_session, "bad", "Sam Barber")
    feed.record_feedback(test_db_session, user.id, "bad", "rejected")

    feed.clear_memory()  # what a restart does

    assert "Sam Barber" not in _first_artists(user, test_db_session, "new")


def test_a_known_artist_drops_only_after_a_second_rejection(user, test_db_session):
    _song_by(test_db_session, "bad1", "Zach Bryan")
    _song_by(test_db_session, "bad2", "Zach Bryan")
    params = FeedParams(tab="for_you", source="known")

    feed.record_feedback(test_db_session, user.id, "bad1", "rejected")
    assert "zach bryan" not in feed._plan(user, test_db_session, params).penalised

    feed.record_feedback(test_db_session, user.id, "bad2", "rejected")
    plan = feed._plan(user, test_db_session, params)
    assert "zach bryan" in plan.penalised
    assert plan.direct[-1].name == "Zach Bryan"


def test_adding_a_song_makes_up_for_rejecting_one(user, test_db_session):
    _song_by(test_db_session, "bad", "Sam Barber")
    _song_by(test_db_session, "good", "Sam Barber")
    feed.record_feedback(test_db_session, user.id, "bad", "rejected")
    feed.record_feedback(test_db_session, user.id, "good", "added")

    assert feed._plan(user, test_db_session, FeedParams(tab="for_you")).penalised == set()


def test_an_added_artist_leads_right_away_with_a_true_reason(user, test_db_session):
    _song_by(test_db_session, "good", "Diljit Dosanjh")
    feed.record_feedback(test_db_session, user.id, "good", "added")

    known = next_tracks(user, test_db_session, FeedParams(tab="for_you", source="known"), limit=6).tracks
    new = next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=6).tracks

    assert "More from Diljit Dosanjh, whose music you added" in {track["reason"] for track in known}
    assert "Fans of Diljit Dosanjh also listen to Karan Aujla" in {track["reason"] for track in new}


def test_rejecting_a_song_removes_the_artist_from_waiting_songs(user, test_db_session):
    params = FeedParams(tab="for_you", source="new")
    first = next_tracks(user, test_db_session, params, limit=1).tracks[0]
    artist = first["artists"][0]["name"]
    waiting = feed._reserves[(user.id, params.key())]
    assert artist in {track["artists"][0]["name"] for track in waiting}

    feed.record_feedback(test_db_session, user.id, first["id"], "rejected")

    assert waiting and artist not in {track["artists"][0]["name"] for track in waiting}


def test_rejecting_one_song_keeps_the_rest_of_an_artist_asked_for_by_name(user, test_db_session):
    params = FeedParams(tab="vibe", vibe="zach bryan")
    key = (user.id, params.key())
    feed._reserves[key] = [{"id": "x", "artists": [{"name": "Zach Bryan"}]}]
    _song_by(test_db_session, "bad", "Zach Bryan")

    feed.record_feedback(test_db_session, user.id, "bad", "rejected")

    assert len(feed._reserves[key]) == 1


def test_adding_a_song_rebuilds_the_open_list_and_drops_the_others(user, test_db_session, fake_world):
    other, open_list = FeedParams(tab="for_you", source="known"), FeedParams(tab="for_you", source="new")
    next_tracks(user, test_db_session, other, limit=1)
    next_tracks(user, test_db_session, open_list, limit=1)
    fake_world["app.engine.feed._start_refill"].reset_mock()
    _song_by(test_db_session, "good", "Diljit Dosanjh")

    feed.record_feedback(test_db_session, user.id, "good", "added")

    fake_world["app.engine.feed._start_refill"].assert_called_once_with(user.id, open_list)
    assert (user.id, other.key()) not in feed._reserves
    with patch("app.engine.feed.SessionLocal", return_value=test_db_session), patch.object(test_db_session, "close"):
        feed._refill(user.id, open_list)
    waiting = feed._reserves[(user.id, open_list.key())]
    assert "Karan Aujla" in {track["artists"][0]["name"] for track in waiting}


def test_a_failed_rebuild_keeps_the_waiting_songs(user, test_db_session):
    params = FeedParams(tab="for_you", source="new")
    next_tracks(user, test_db_session, params, limit=1)
    before = list(feed._reserves[(user.id, params.key())])
    _song_by(test_db_session, "good", "Diljit Dosanjh")
    feed.record_feedback(test_db_session, user.id, "good", "added")

    with (
        patch("app.engine.feed.SessionLocal", return_value=test_db_session),
        patch.object(test_db_session, "close"),
        patch("app.engine.feed._build", side_effect=RuntimeError("Deezer is down")),
    ):
        feed._refill(user.id, params)

    assert before and feed._reserves[(user.id, params.key())] == before
    assert not feed._refilling


# --- For You built from the user's playlists ---


def _playlist(db, user, playlist_id, songs, saved_days_ago=10):
    """A synced playlist of (spotify_id, name, artist)."""
    from datetime import datetime, timedelta, timezone

    from app.models import LibrarySong, LibrarySync, Song

    now = datetime.now(timezone.utc)
    for spotify_id, name, artist in songs:
        db.merge(Song(spotify_id=spotify_id, name=name, artists=[{"name": artist}]))
        db.add(LibrarySong(user_id=user.id, spotify_id=spotify_id, source=playlist_id, added_at=now - timedelta(days=saved_days_ago)))
    db.merge(LibrarySync(user_id=user.id, status="done", songs=len(songs), finished_at=now, last_done_at=now))
    db.commit()


def _country(prefix="c", artist="Zach Bryan", count=8):
    return [(f"{prefix}{i}", f"{prefix} song {i}", artist) for i in range(count)]


@pytest.fixture()
def playlist_world():
    """Two playlists; people who play "c song 0" also play six songs by artists the user doesn't know."""
    similar = {("Zach Bryan", "c song 0"): [(f"Band {i}", f"Tune {i}", 1 - i / 10) for i in range(6)]}
    found = lambda artist, title: {
        "id": 9000 + int(title[-1]), "title": title, "rank": 500_000, "isrc": f"I{9000 + int(title[-1])}",
        "artist": {"id": 900 + int(title[-1]), "name": artist}, "album": {},
    }
    with (
        patch("app.engine.feed.get_my_playlists", return_value=[{"id": "p1", "name": "Campfire"}, {"id": "p2", "name": "Old one"}]),
        patch("app.engine.feed.similar_songs", side_effect=lambda songs, run: {song: similar.get(song, []) for song in songs}) as similar_mock,
        patch("app.engine.feed.search_song", side_effect=found),
    ):
        yield similar_mock


def test_for_you_uses_songs_played_alongside_a_playlist(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country())

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar", source="new"), limit=20).tracks

    assert tracks[0]["name"] == "Tune 0"
    assert tracks[0]["reason"] == "Often played with c song 0, in Campfire"


def test_mix_skips_the_most_obvious_matches(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country())

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="mix", source="new"), limit=20).tracks

    assert tracks[0]["name"] == "Tune 2"
    assert not {"Tune 0", "Tune 1"} & {track["name"] for track in tracks}


def test_for_you_adds_popular_unsaved_songs_by_the_playlists_artists(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country() + [("hit", "Zach Bryan 0", "Zach Bryan")])

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", source="known"), limit=20).tracks

    assert tracks[0]["name"] == "Zach Bryan 1"  # their biggest song is saved, so the next one
    assert tracks[0]["reason"] == "More from Zach Bryan, who's in Campfire"


def test_a_playlist_with_no_song_data_uses_similar_artists(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country("d", "Diljit Dosanjh"))

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=20).tracks

    assert tracks[0]["name"] == "Karan Aujla 0"
    assert tracks[0]["reason"] == "Fans of Diljit Dosanjh also listen to Karan Aujla"


def test_only_playlists_used_in_the_period_count(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country())
    _playlist(test_db_session, user, "p2", _country("d", "Diljit Dosanjh"), saved_days_ago=900)

    groups = lambda period: [group.name for group in feed._plan(user, test_db_session, FeedParams(tab="for_you", period=period)).groups]

    assert groups("year") == ["Campfire"]
    assert groups("all") == ["Campfire", "Old one"]


def test_a_song_added_in_the_app_steers_its_playlist_before_the_next_sync(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country())
    _song_by(test_db_session, "fresh", "Diljit Dosanjh")
    feed.record_feedback(test_db_session, user.id, "fresh", "added", "p1")

    group = feed._plan(user, test_db_session, FeedParams(tab="for_you")).groups[0]

    assert group.songs[0].spotify_id == "fresh"


def test_rejected_artists_and_shown_titles_stay_out_of_playlist_picks(user, test_db_session, playlist_world):
    from app.models import Song

    _playlist(test_db_session, user, "p1", _country())
    _song_by(test_db_session, "bad", "Band 2")
    feed.record_feedback(test_db_session, user.id, "bad", "rejected")
    test_db_session.add(Song(spotify_id="other-id", name="Tune 3", artists=[{"name": "Band 3"}]))
    test_db_session.commit()
    feed.mark_seen(test_db_session, user.id, ["other-id"])

    names = {t["name"] for t in next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=20).tracks}

    assert "Tune 4" in names and not {"Tune 2", "Tune 3"} & names


def test_for_you_still_works_when_no_playlist_gives_anything(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country("x", "Nobody Known"))

    assert next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=10).tracks


def test_a_match_listed_twice_for_one_song_counts_once(user, test_db_session, playlist_world):
    twice = [("Band 1", "Tune 1", 0.6), ("Band 1", "Tune 1", 0.6), ("Band 0", "Tune 0", 1.0)]
    playlist_world.side_effect = lambda songs, run: {("Zach Bryan", "c song 0"): twice}
    _playlist(test_db_session, user, "p1", _country())

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar", source="new"), limit=20).tracks

    assert [track["name"] for track in tracks[:2]] == ["Tune 0", "Tune 1"]
    assert tracks[1]["reason"] == "Often played with c song 0, in Campfire"


def test_a_known_artist_with_an_unusual_credit_is_not_called_new(user, test_db_session, playlist_world):
    playlist_world.side_effect = lambda songs, run: {("Zach Bryan", "c song 0"): [("Zach Bryan ft. Someone", "Tune 1", 1.0), ("Band 0", "Tune 0", 0.5)]}
    own = {"id": 9001, "title": "Tune 1", "rank": 1, "isrc": "I9001", "artist": {"id": 1, "name": "Zach Bryan"}, "album": {}}
    _playlist(test_db_session, user, "p1", _country())

    with patch("app.engine.feed.search_song", side_effect=lambda artist, title: own if title == "Tune 1" else None):
        tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar", source="new"), limit=20).tracks

    assert "Zach Bryan" not in {track["artists"][0]["name"] for track in tracks}


def test_similar_artists_backed_by_two_of_the_playlists_artists_come_first(user, test_db_session, playlist_world):
    playlist_world.side_effect = lambda songs, run: {}
    _playlist(test_db_session, user, "p1", _country("c", "Zach Bryan", 7) + _country("n", "Noah Kahan", 1))

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=20).tracks

    assert tracks[0]["reason"] == "Fans of Zach Bryan and Noah Kahan also listen to Sam Barber"


def test_a_song_added_in_the_app_and_then_synced_is_in_its_playlist_once(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country())
    feed.record_feedback(test_db_session, user.id, "c0", "added", "p1")

    group = feed._plan(user, test_db_session, FeedParams(tab="for_you")).groups[0]

    assert [song.spotify_id for song in group.songs].count("c0") == 1


def _shown(db, user, artist, count, prefix="old"):
    from app.models import Song

    for i in range(count):
        db.add(Song(spotify_id=f"{prefix}{i}", name=f"{prefix} {i}", artists=[{"name": artist}]))
    db.commit()
    feed.mark_seen(db, user.id, [f"{prefix}{i}" for i in range(count)])


def test_passed_over_songs_count_since_the_last_add(user, test_db_session):
    _shown(test_db_session, user, "Gunna", 3)
    feed.record_feedback(test_db_session, user.id, "old2", "added")
    _shown(test_db_session, user, "Gunna", 2, prefix="new")
    _shown(test_db_session, user, "Future", 4, prefix="f")
    feed._record(test_db_session, user.id, ["f0"], feedback="saved")

    assert feed._passed_over(test_db_session, user.id) == {"gunna": 2, "future": 4}


def test_a_playlist_artist_the_user_keeps_passing_on_drops_behind_the_others(user, test_db_session, playlist_world):
    _playlist(test_db_session, user, "p1", _country("c", "Zach Bryan", 6) + _country("n", "Noah Kahan", 3))
    params = FeedParams(tab="for_you", source="known")
    first = lambda: next_tracks(user, test_db_session, params, limit=20).tracks[0]["artists"][0]["name"]
    assert first() == "Zach Bryan"

    _shown(test_db_session, user, "Zach Bryan", 5)
    feed.clear_memory()

    assert first() == "Noah Kahan"


def test_a_new_artist_passed_on_twice_goes_behind_the_others(user, test_db_session, playlist_world):
    playlist_world.side_effect = lambda songs, run: {}
    _playlist(test_db_session, user, "p1", _country("c", "Zach Bryan", 7) + _country("n", "Noah Kahan", 1))
    _shown(test_db_session, user, "Sam Barber", 2)

    names = [t["artists"][0]["name"] for t in next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=20).tracks]

    assert names[0] != "Sam Barber" and names[-1] == "Sam Barber"


def test_a_label_is_not_suggested_as_a_new_artist(user, test_db_session, playlist_world, fake_world):
    playlist_world.side_effect = lambda songs, run: {}

    def label_songs(artist_id, limit=50):
        songs = _top_songs(artist_id, limit)
        if artist_id == 10:  # every song is credited to someone else too, as on Quality Control's page
            songs = [{**song, "contributors": [{"id": 10}, {"id": 77}]} for song in songs]
        return songs

    fake_world["app.engine.feed.top_songs"].side_effect = label_songs
    _playlist(test_db_session, user, "p1", _country())

    names = {t["artists"][0]["name"] for t in next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=20).tracks}

    assert names and "Sam Barber" not in names


@pytest.mark.parametrize("in_playlist", [True, False])
def test_for_you_leaves_out_christmas_songs(user, test_db_session, playlist_world, fake_world, in_playlist):
    playlist_world.side_effect = lambda songs, run: {("Zach Bryan", "c song 0"): [("Band 1", "Blue Christmas 1", 1.0), ("Band 2", "Tune 2", 0.5)]}
    fake_world["app.engine.feed.top_songs"].side_effect = lambda artist_id, limit=50: [
        {**song, "title": f"Christmas {song['id']}"} if song["id"] % 100 < 3 else song for song in _top_songs(artist_id, limit)
    ]
    if in_playlist:
        _playlist(test_db_session, user, "p1", _country())

    names = [t["name"] for t in next_tracks(user, test_db_session, FeedParams(tab="for_you", discovery="familiar"), limit=20).tracks]

    assert names and not [name for name in names if "Christmas" in name]


def test_a_known_artist_deezer_spells_differently_is_not_called_new(user, test_db_session, playlist_world):
    from app.models import ArtistName

    playlist_world.side_effect = lambda songs, run: {}
    _playlist(test_db_session, user, "p1", _country() + [("j1", "J one", "S\u00e4m Barber"), ("j2", "J two", "S\u00e4m Barber")])
    test_db_session.add(ArtistName(name_key="s\u00e4m barber", deezer_id=10))  # Deezer's lists call them Sam Barber
    test_db_session.commit()

    tracks = next_tracks(user, test_db_session, FeedParams(tab="for_you", source="new"), limit=20).tracks

    assert tracks and "Sam Barber" not in {track["artists"][0]["name"] for track in tracks}


def _lookup_with_energy(energy_of):
    def lookup(isrcs):
        found = {isrc: energy_of(int(isrc[1:])) for isrc in isrcs}
        return {isrc: {"spotify_id": f"sp-{isrc[1:]}", "features": None if energy is None else {**FEATURES, "energy": energy}} for isrc, energy in found.items()}

    return lookup


def test_low_energy_leaves_out_louder_songs_and_songs_with_unknown_sound(user, test_db_session, fake_world):
    energies = [0.8, 0.3, None]
    fake_world["app.engine.feed.lookup_by_isrc"].side_effect = _lookup_with_energy(lambda deezer_id: energies[deezer_id % 3])

    tracks = next_tracks(user, test_db_session, FeedParams(tab="vibe", energy="low"), limit=20).tracks

    assert tracks
    assert {track["sound"]["energy"] for track in tracks} == {0.3}


def test_low_energy_looks_past_songs_already_known_to_be_loud(user, test_db_session, fake_world):
    # Only each artist's last song is quiet, so the first list can miss it. The loud ones must not be picked again.
    fake_world["app.engine.feed.lookup_by_isrc"].side_effect = _lookup_with_energy(lambda deezer_id: 0.3 if deezer_id % 100 == 5 else 0.8)
    params = FeedParams(tab="vibe", energy="low")

    found = []
    for _ in range(4):
        tracks = next_tracks(user, test_db_session, params, limit=20).tracks
        found += tracks
        feed.mark_seen(test_db_session, user.id, [track["id"] for track in tracks])

    assert _song_id(1, 5) in {track["id"] for track in found}
    assert all(track["sound"]["energy"] == 0.3 for track in found)


def test_low_energy_shows_songs_with_unknown_sound_when_nothing_else_is_left(user, test_db_session, fake_world):
    fake_world["app.engine.feed.lookup_by_isrc"].side_effect = _lookup_with_energy(lambda deezer_id: None)

    assert next_tracks(user, test_db_session, FeedParams(tab="vibe", energy="low"), limit=5).tracks
