import json

import httpx
import pytest
import respx

from app.spotify.client import (
    add_items_to_playlist,
    create_playlist,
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


@respx.mock
def test_get_my_playlists_follows_pagination():
    page_two = "https://api.spotify.com/v1/me/playlists?offset=50&limit=50"
    respx.get(page_two).mock(return_value=httpx.Response(200, json={"items": [{"id": "p2"}], "next": None}))
    respx.get("https://api.spotify.com/v1/me/playlists", params={"limit": "50"}).mock(
        return_value=httpx.Response(200, json={"items": [{"id": "p1"}], "next": page_two})
    )

    playlists = get_my_playlists("fake-token")

    assert [playlist["id"] for playlist in playlists] == ["p1", "p2"]


@respx.mock
def test_add_items_to_playlist_posts_uris():
    route = respx.post("https://api.spotify.com/v1/playlists/p1/items").mock(
        return_value=httpx.Response(201, json={"snapshot_id": "s"})
    )

    add_items_to_playlist("fake-token", "p1", ["spotify:track:1"])

    assert json.loads(route.calls.last.request.content) == {"uris": ["spotify:track:1"]}


@respx.mock
def test_add_items_to_playlist_raises_on_403():
    respx.post("https://api.spotify.com/v1/playlists/p1/items").mock(return_value=httpx.Response(403))

    with pytest.raises(httpx.HTTPStatusError):
        add_items_to_playlist("fake-token", "p1", ["spotify:track:1"])


@respx.mock
def test_create_playlist_posts_private_playlist():
    created = {"id": "new", "name": "Late Night"}
    route = respx.post("https://api.spotify.com/v1/me/playlists").mock(return_value=httpx.Response(201, json=created))

    playlist = create_playlist("fake-token", "Late Night")

    assert json.loads(route.calls.last.request.content) == {"name": "Late Night", "public": False}
    assert playlist == created
