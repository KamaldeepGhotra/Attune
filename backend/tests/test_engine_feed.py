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
NAMES = {1: "Zach Bryan", 2: "Noah Kahan", 3: "Diljit Dosanjh", 10: "Sam Barber", 11: "Wyatt Flores", 12: "Big Star", 13: "Dom Ellis", 14: "Karan Aujla"}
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
    assert test_db_session.query(UserSong).filter_by(user_id=user.id).count() == len(result.tracks)


def test_next_tracks_never_repeats_a_shown_song(user, test_db_session):
    first = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=4)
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
    assert graph["reason"] in {"Sounds like Heading South in Gym", "Sounds like Stick Season in Gym"}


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


def _sync_library(db, user, songs):
    """Store a finished library sync with these (spotify_id, name, artist, features) songs."""
    from datetime import datetime, timezone

    from app.models import LibrarySong, LibrarySync, Song

    for spotify_id, name, artist, features in songs:
        db.add(Song(spotify_id=spotify_id, name=name, artists=[{"name": artist}], **(features or {})))
        db.add(LibrarySong(user_id=user.id, spotify_id=spotify_id, source="liked"))
    now = datetime.now(timezone.utc)
    db.add(LibrarySync(user_id=user.id, status="done", songs=len(songs), finished_at=now, last_done_at=now))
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
    assert graph[0]["reason"] == "Sounds like Quiet 0 (saved)"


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

    direct = feed._for_you_direct(top, snapshot)

    assert [seed.name for seed in direct] == ["Zach Bryan", "Drake", "Kanye West", "Noah Kahan", "J. Cole"]
    assert direct[0].weight > direct[-1].weight


def test_a_song_where_the_users_artist_is_featured_says_with(user, test_db_session, fake_world):
    fake_world["app.engine.feed.top_songs"].side_effect = lambda artist_id, limit=50: [
        {**song, "artist": {"id": 99, "name": "Someone Else"}} if artist_id == 1 else song for song in _top_songs(artist_id)
    ]

    result = next_tracks(user, test_db_session, FeedParams(tab="for_you"), limit=20)

    featured = [track for track in result.tracks if track["artists"][0]["name"] == "Someone Else"]
    assert featured and featured[0]["reason"] == "With Zach Bryan, who you play a lot"
