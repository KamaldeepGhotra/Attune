import httpx
import respx

from app.spotify.client import (
    get_current_user_profile,
    get_my_playlists,
    get_playlist_tracks,
    get_top_tracks,
    search_tracks,
)


@respx.mock
def test_get_current_user_profile_returns_parsed_json():
    respx.get("https://api.spotify.com/v1/me").mock(
        return_value=httpx.Response(200, json={"id": "spotify_abc123", "display_name": "Test User"})
    )

    profile = get_current_user_profile("fake-token")

    assert profile["id"] == "spotify_abc123"


@respx.mock
def test_get_top_tracks_returns_items_list():
    respx.get("https://api.spotify.com/v1/me/top/tracks").mock(
        return_value=httpx.Response(
            200,
            json={"items": [{"id": "track1", "name": "Song One"}, {"id": "track2", "name": "Song Two"}]},
        )
    )

    tracks = get_top_tracks("fake-token", limit=2)

    assert len(tracks) == 2
    assert tracks[0]["id"] == "track1"


@respx.mock
def test_get_top_tracks_sends_the_requested_time_range():
    route = respx.get("https://api.spotify.com/v1/me/top/tracks").mock(
        return_value=httpx.Response(200, json={"items": []})
    )

    get_top_tracks("fake-token", time_range="long_term")

    assert route.calls.last.request.url.params["time_range"] == "long_term"


@respx.mock
def test_get_my_playlists_returns_playlist_items():
    respx.get("https://api.spotify.com/v1/me/playlists").mock(
        return_value=httpx.Response(200, json={"items": [{"id": "p1", "name": "Gym"}]})
    )

    playlists = get_my_playlists("fake-token")

    assert playlists == [{"id": "p1", "name": "Gym"}]


@respx.mock
def test_get_playlist_tracks_unwraps_items_and_skips_local_missing_and_non_track_entries():
    respx.get("https://api.spotify.com/v1/playlists/p1/items").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {"is_local": False, "item": {"id": "t1", "type": "track", "name": "Song One"}},
                    {"is_local": True, "item": {"id": None, "type": "track", "name": "Local File"}},
                    {"is_local": False, "item": None},
                    {"is_local": False, "item": {"id": "e1", "type": "episode", "name": "Podcast"}},
                ]
            },
        )
    )

    tracks = get_playlist_tracks("fake-token", "p1")

    assert tracks == [{"id": "t1", "type": "track", "name": "Song One"}]


@respx.mock
def test_search_tracks_returns_items_list():
    route = respx.get("https://api.spotify.com/v1/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "tracks": {
                    "items": [
                        {"id": "track1", "name": "Song One", "artists": [{"name": "Artist One"}]},
                        {"id": "track2", "name": "Song Two", "artists": [{"name": "Artist Two"}]},
                    ]
                }
            },
        )
    )

    tracks = search_tracks("fake-token", "dream pop", limit=2)

    assert len(tracks) == 2
    assert tracks[0]["id"] == "track1"
    assert route.calls.last.request.url.params["type"] == "track"
    assert route.calls.last.request.url.params["q"] == "dream pop"
    assert route.calls.last.request.url.params["limit"] == "2"
