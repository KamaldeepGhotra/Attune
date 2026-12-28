from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app import guests, limits
from app.dependencies import call_with_fresh_token
from app.engine import feed, library
from app.engine.feed import FeedParams
from app.main import app
from app.models import LibrarySong, LibrarySync, Song, User, UserSong
from app.spotify import oauth

GYM, FOLK = "3lVzlSt4PkFeBkot8DMlTZ", "0Sm64Lu6z1OK8yM3Oeo4Wx"
LINK = f"https://open.spotify.com/playlist/{GYM}?si=abc123"


def _track(number, artist="Zach Bryan"):
    return {
        "id": f"t{number}",
        "name": f"Song {number}",
        "uri": f"spotify:track:t{number}",
        "type": "track",
        "artists": [{"name": artist, "id": "a1"}],
        "album": {"images": []},
        "external_ids": {"isrc": f"I{number}"},
        "added_at": "2019-05-01T00:00:00Z",
    }


def _spotify_error(status):
    request = httpx.Request("GET", "https://api.spotify.com")
    return httpx.HTTPStatusError("error", request=request, response=httpx.Response(status, request=request))


@pytest.fixture(autouse=True)
def fresh_state():
    def clear():
        for limit in (limits.NEW_GUESTS_PER_ADDRESS, limits.NEW_GUESTS, limits.VIBES_PER_GUEST, limits.GUEST_VIBES):
            limit.clear()
        feed.clear_memory()
        library.clear_memory()

    clear()
    with patch("app.dependencies.app_token", return_value="app-token"), patch("app.engine.library._spawn") as spawn:
        yield spawn
    clear()


@pytest.fixture()
def tracks():
    with patch("app.guests.get_all_playlist_tracks", return_value=[_track(i) for i in range(10)]) as mock:
        yield mock


@pytest.fixture()
def guest_client(test_db_session, tracks):
    client = TestClient(app)
    assert client.post("/guest", json={"links": LINK}).status_code == 201
    return client


@pytest.mark.parametrize(
    "text, expected",
    [
        (LINK, [GYM]),
        (f"spotify:playlist:{GYM}", [GYM]),
        (f"https://open.spotify.com/intl-de/playlist/{GYM}", [GYM]),
        (f"{LINK}\nhttps://open.spotify.com/playlist/{FOLK} {LINK}", [GYM, FOLK]),
        ("https://open.spotify.com/album/3lVzlSt4PkFeBkot8DMlTZ", []),
        ("https://open.spotify.com/playlist/../../me", []),
        (f"https://open.spotify.com/playlist/{GYM}extra", []),
        ("my gym songs", []),
    ],
)
def test_playlist_links_are_found_in_pasted_text(text, expected):
    assert guests.playlist_ids(text) == expected


def test_a_playlist_link_logs_a_guest_in_with_its_songs(test_db_session, tracks, fresh_state):
    client = TestClient(app)

    response = client.post("/guest", json={"links": LINK})

    assert response.status_code == 201
    guest = test_db_session.query(User).one()
    assert guest.is_guest
    tracks.assert_called_once_with("app-token", GYM, max_tracks=guests.MAX_SONGS)
    assert test_db_session.query(LibrarySong).filter_by(user_id=guest.id, source=GYM).count() == 10
    fresh_state.assert_called_once_with(guest.id)  # sound and artist links load in the background
    assert client.get("/me").json() == {"display_name": "Guest", "image_url": None, "guest": True}
    assert client.get("/library/status").json()["status"] == "running"


@pytest.mark.parametrize("links", ["", "hello", " ".join(f"spotify:playlist:{'a' * 21}{i}" for i in range(6))])
def test_no_link_or_too_many_is_refused(test_db_session, links):
    assert TestClient(app).post("/guest", json={"links": links}).status_code == 422


def test_a_private_or_empty_playlist_says_so_and_leaves_no_guest(test_db_session, tracks):
    tracks.side_effect = _spotify_error(404)
    assert TestClient(app).post("/guest", json={"links": LINK}).status_code == 404
    tracks.side_effect, tracks.return_value = None, []
    assert TestClient(app).post("/guest", json={"links": LINK}).status_code == 404
    assert test_db_session.query(User).count() == 0


def test_a_busy_spotify_is_reported_as_busy(test_db_session, tracks):
    tracks.side_effect = _spotify_error(429)
    response = TestClient(app).post("/guest", json={"links": LINK})
    assert (response.status_code, response.json()["detail"]) == (503, "spotify_busy")


def test_one_address_can_only_start_so_many_guests(test_db_session, tracks):
    client = TestClient(app)
    codes = [client.post("/guest", json={"links": LINK}).status_code for _ in range(limits.NEW_GUESTS_PER_ADDRESS.count + 1)]
    assert codes[-2:] == [201, 429]


def test_guests_cannot_write_to_spotify(guest_client):
    assert guest_client.post("/playlists", json={"name": "x"}).status_code == 403
    assert guest_client.post(f"/playlists/{GYM}/items", json={"uri": "spotify:track:t1"}).status_code == 403


def test_a_guests_playlists_are_the_ones_they_linked(guest_client):
    with patch("app.routers.playlists.get_playlist", return_value={"id": GYM, "name": "Gym", "images": None}):
        assert guest_client.get("/playlists").json() == [{"id": GYM, "name": "Gym", "image_url": None, "track_count": 10}]


def test_leaving_deletes_the_guest(guest_client, test_db_session):
    guest_client.post("/feedback", json={"track_id": "x", "action": "rejected"})

    guest_client.post("/auth/logout")

    for table in (User, LibrarySong, LibrarySync, UserSong):
        assert test_db_session.query(table).count() == 0


def test_old_guests_are_deleted_and_nobody_else(test_db_session):
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    test_db_session.add_all(
        [User(spotify_user_id="kam", connected_at=long_ago), User(spotify_user_id="guest:old", connected_at=long_ago), User(spotify_user_id="guest:new")]
    )
    test_db_session.commit()

    guests.delete_old(test_db_session)

    assert {user.spotify_user_id for user in test_db_session.query(User)} == {"kam", "guest:new"}


def test_a_guests_plan_comes_from_their_playlists_however_old(guest_client, test_db_session):
    guest = test_db_session.query(User).one()
    with (
        patch("app.engine.feed.get_playlist_name", return_value="Gym"),
        patch("app.engine.seeds.for_you", side_effect=AssertionError("guests have no Spotify account to read")),
        patch("app.engine.feed.get_my_playlists", side_effect=AssertionError("guests have no Spotify account to read")),
    ):
        plan = feed._plan(guest, test_db_session, FeedParams(tab="for_you", period="all"))

    assert [group.name for group in plan.groups] == ["Gym"]
    assert plan.known_names == {"zach bryan"}
    assert plan.direct_reason("Zach Bryan", False) == "More from Zach Bryan, who's in your playlists"


def test_a_guests_feed_uses_all_their_songs_whatever_period_is_asked_for(guest_client):
    with patch("app.routers.feed.next_tracks", return_value=feed.FeedResult(tracks=[])) as mock:
        guest_client.get("/feed", params={"tab": "for_you", "period": "6m"})
    assert mock.call_args.args[2].period == "all"


def test_guests_get_a_limited_number_of_described_vibes(guest_client, test_db_session):
    guest = test_db_session.query(User).one()
    with patch("app.engine.feed.read_vibe") as read_vibe:
        for number in range(limits.VIBES_PER_GUEST.count):
            feed._reading_for(f"vibe {number}", guest)
        feed._reading_for("vibe 0", guest)  # already read, so free
        with pytest.raises(RuntimeError):
            feed._reading_for("one more", guest)
        feed._reading_for("one more", User(spotify_user_id="kam"))
    assert read_vibe.call_count == limits.VIBES_PER_GUEST.count + 1


def test_finishing_a_guest_loads_sound_and_links(guest_client, test_db_session):
    guest = test_db_session.query(User).one()
    with patch("app.engine.store.get_audio_features", return_value={"t1": {"energy": 0.4}}), patch("app.engine.library.load_links") as links:
        library.finish_guest(test_db_session, guest.id, map)

    assert test_db_session.get(Song, "t1").energy == 0.4
    links.assert_called_once()
    assert library.status(test_db_session, guest.id)["status"] == "done"


def test_an_expired_app_token_is_replaced_once(test_db_session):
    seen = []

    def spotify_call(token):
        seen.append(token)
        if token == "old":
            raise _spotify_error(401)
        return "ok"

    with patch("app.dependencies.app_token", side_effect=lambda rejected=None: "new" if rejected == "old" else "old"):
        assert call_with_fresh_token(User(spotify_user_id="guest:x"), test_db_session, spotify_call) == "ok"
    assert seen == ["old", "new"]


def test_the_app_token_is_reused_until_it_is_rejected():
    request = httpx.Request("POST", oauth.SPOTIFY_TOKEN_URL)
    answers = [httpx.Response(200, request=request, json={"access_token": name, "expires_in": 3600}) for name in ("one", "two")]
    with patch("app.spotify.oauth._app_token", None), patch("app.spotify.oauth.httpx.post", side_effect=answers):
        assert [oauth.app_token(), oauth.app_token(), oauth.app_token(rejected="one"), oauth.app_token()] == ["one", "one", "two", "two"]
