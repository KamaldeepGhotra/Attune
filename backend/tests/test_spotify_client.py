import json

import httpx
import pytest
import respx

from app.spotify.client import (
    add_items_to_playlist,
    create_playlist,
    find_track,
    get_current_user_profile,
    get_my_playlists,
    get_playlist_name,
    get_playlist_tracks,
    get_recently_played_tracks,
    get_saved_tracks,
    get_top_artists,
    get_top_tracks,
    library_contains,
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


@respx.mock
def test_get_top_artists_returns_items():
    route = respx.get("https://api.spotify.com/v1/me/top/artists").mock(
        return_value=httpx.Response(200, json={"items": [{"id": "a1", "name": "Zach Bryan"}]})
    )

    artists = get_top_artists("fake-token", time_range="short_term", limit=10)

    assert artists == [{"id": "a1", "name": "Zach Bryan"}]
    assert route.calls.last.request.url.params["time_range"] == "short_term"


@respx.mock
def test_get_recently_played_unwraps_tracks():
    respx.get("https://api.spotify.com/v1/me/player/recently-played").mock(
        return_value=httpx.Response(200, json={"items": [{"track": {"id": "t1"}, "played_at": "x"}]})
    )

    assert get_recently_played_tracks("fake-token") == [{"id": "t1"}]


@respx.mock
def test_library_contains_batches_and_preserves_order():
    def respond(request):
        uris = request.url.params["uris"].split(",")
        return httpx.Response(200, json=[uri.endswith("0") for uri in uris])

    route = respx.get("https://api.spotify.com/v1/me/library/contains").mock(side_effect=respond)
    ids = [f"t{i}" for i in range(41)]

    result = library_contains("fake-token", ids)

    assert route.call_count == 2
    assert result == [track_id.endswith("0") for track_id in ids]
    assert route.calls[0].request.url.params["uris"].startswith("spotify:track:t0,")


def _search_result(name: str, artist: str) -> dict:
    return {"tracks": {"items": [{"id": "x", "name": name, "artists": [{"name": artist}]}]}}


@respx.mock
def test_find_track_accepts_matching_artist_and_title():
    route = respx.get("https://api.spotify.com/v1/search").mock(
        return_value=httpx.Response(200, json=_search_result("Indigo (feat. Avery Anna)", "Sam Barber"))
    )

    track = find_track("fake-token", "Indigo", "sam barber")

    assert track["id"] == "x"
    assert route.calls.last.request.url.params["q"] == 'track:"Indigo" artist:"sam barber"'


@respx.mock
def test_find_track_rejects_other_artist():
    respx.get("https://api.spotify.com/v1/search").mock(
        return_value=httpx.Response(200, json=_search_result("Indigo", "Karaoke Stars"))
    )

    assert find_track("fake-token", "Indigo", "Sam Barber") is None


@respx.mock
def test_find_track_rejects_different_title_with_same_prefix():
    respx.get("https://api.spotify.com/v1/search").mock(
        return_value=httpx.Response(200, json=_search_result("Lovely", "Sam Barber"))
    )

    assert find_track("fake-token", "Love", "Sam Barber") is None


@respx.mock
def test_get_saved_tracks_unwraps_tracks():
    respx.get("https://api.spotify.com/v1/me/tracks").mock(
        return_value=httpx.Response(200, json={"items": [{"track": {"id": "t1"}, "added_at": "x"}]})
    )

    assert get_saved_tracks("fake-token") == [{"id": "t1"}]


@respx.mock
def test_get_playlist_name_returns_name():
    respx.get("https://api.spotify.com/v1/playlists/p1").mock(return_value=httpx.Response(200, json={"name": "Gym"}))

    assert get_playlist_name("fake-token", "p1") == "Gym"


@respx.mock
def test_get_all_saved_tracks_follows_next_pages():
    from app.spotify.client import get_all_saved_tracks

    second = "https://api.spotify.com/v1/me/tracks?offset=50&limit=50"
    respx.get(second).mock(return_value=httpx.Response(200, json={"items": [{"track": {"id": "t2", "type": "track"}}], "next": None}))
    respx.get("https://api.spotify.com/v1/me/tracks").mock(
        return_value=httpx.Response(200, json={"items": [{"track": {"id": "t1", "type": "track"}}, {"track": None}], "next": second})
    )

    assert [track["id"] for track in get_all_saved_tracks("token")] == ["t1", "t2"]


@respx.mock
def test_get_all_playlist_tracks_follows_next_and_skips_local_and_non_tracks():
    from app.spotify.client import get_all_playlist_tracks

    second = "https://api.spotify.com/v1/playlists/p1/items?offset=50&limit=50"
    respx.get(second).mock(return_value=httpx.Response(200, json={"items": [{"item": {"id": "t3", "type": "track"}}], "next": None}))
    respx.get("https://api.spotify.com/v1/playlists/p1/items").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {"item": {"id": "t1", "type": "track"}},
                    {"item": {"id": "local", "type": "track"}, "is_local": True},
                    {"item": {"id": "ep", "type": "episode"}},
                    {"item": None},
                ],
                "next": second,
            },
        )
    )

    assert [track["id"] for track in get_all_playlist_tracks("token", "p1")] == ["t1", "t3"]


@respx.mock
def test_reading_a_long_list_keeps_dates_and_survives_a_hiccup():
    from app.spotify.client import get_all_saved_tracks

    item = {"added_at": "2026-01-02T00:00:00Z", "track": {"id": "t1", "type": "track"}}
    route = respx.get("https://api.spotify.com/v1/me/tracks").mock(
        side_effect=[httpx.Response(502), httpx.Response(200, json={"items": [item], "next": None})]
    )

    assert get_all_saved_tracks("token") == [{"id": "t1", "type": "track", "added_at": "2026-01-02T00:00:00Z"}]
    assert route.call_count == 2
