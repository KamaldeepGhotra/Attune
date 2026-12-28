import time

import httpx

from app.matching import base_title, is_same_song

SPOTIFY_API_BASE = "https://api.spotify.com/v1"
PAGE_ATTEMPTS = 3


def get_current_user_profile(access_token: str) -> dict:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    response.raise_for_status()
    return response.json()


def get_top_tracks(access_token: str, limit: int = 20, time_range: str = "medium_term") -> list[dict]:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/me/top/tracks",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"limit": limit, "time_range": time_range},
    )
    response.raise_for_status()
    return response.json()["items"]


def get_my_playlists(access_token: str) -> list[dict]:
    headers = {"Authorization": f"Bearer {access_token}"}
    response = httpx.get(f"{SPOTIFY_API_BASE}/me/playlists", headers=headers, params={"limit": 50})
    response.raise_for_status()
    page = response.json()
    playlists = page["items"]
    while page.get("next"):
        response = httpx.get(page["next"], headers=headers)
        response.raise_for_status()
        page = response.json()
        playlists.extend(page["items"])
    return playlists


def add_items_to_playlist(access_token: str, playlist_id: str, uris: list[str]) -> None:
    response = httpx.post(
        f"{SPOTIFY_API_BASE}/playlists/{playlist_id}/items",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"uris": uris},
    )
    response.raise_for_status()


def create_playlist(access_token: str, name: str) -> dict:
    response = httpx.post(
        f"{SPOTIFY_API_BASE}/me/playlists",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"name": name, "public": False},
    )
    response.raise_for_status()
    return response.json()


def get_playlist_tracks(access_token: str, playlist_id: str, limit: int = 50) -> list[dict]:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/playlists/{playlist_id}/items",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"limit": limit},
    )
    response.raise_for_status()
    return [
        entry["item"]
        for entry in response.json()["items"]
        if entry.get("item") and not entry.get("is_local") and entry["item"].get("type") == "track"
    ]


def search_tracks(access_token: str, query: str, limit: int = 5) -> list[dict]:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/search",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"q": query, "type": "track", "limit": limit},
    )
    response.raise_for_status()
    return response.json()["tracks"]["items"]

def get_top_artists(access_token: str, time_range: str = "medium_term", limit: int = 20) -> list[dict]:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/me/top/artists",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"limit": limit, "time_range": time_range},
    )
    response.raise_for_status()
    return response.json()["items"]


def get_recently_played_tracks(access_token: str, limit: int = 50) -> list[dict]:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/me/player/recently-played",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"limit": limit},
    )
    response.raise_for_status()
    return [item["track"] for item in response.json()["items"] if item.get("track")]


def library_contains(access_token: str, track_ids: list[str]) -> list[bool]:
    """Whether each song is saved in the user's library, in the same order as track_ids."""
    saved: list[bool] = []
    for start in range(0, len(track_ids), 40):
        batch = track_ids[start : start + 40]
        response = httpx.get(
            f"{SPOTIFY_API_BASE}/me/library/contains",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"uris": ",".join(f"spotify:track:{track_id}" for track_id in batch)},
        )
        response.raise_for_status()
        saved.extend(response.json())
    return saved


def find_track(access_token: str, title: str, artist: str) -> dict | None:
    """The Spotify version of a song found elsewhere, only if the artist and title really match."""
    results = search_tracks(access_token, f'track:"{title}" artist:"{artist}"', limit=3)
    wanted = base_title(title)
    for track in results:
        same_artist = any(credit["name"].lower() == artist.lower() for credit in track.get("artists", []))
        if same_artist and is_same_song(base_title(track["name"]), wanted):
            return track
    return None


def get_saved_tracks(access_token: str, limit: int = 50) -> list[dict]:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/me/tracks",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"limit": limit},
    )
    response.raise_for_status()
    return [item["track"] for item in response.json()["items"] if item.get("track")]


def get_playlist_name(access_token: str, playlist_id: str) -> str:
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/playlists/{playlist_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"fields": "name"},
    )
    response.raise_for_status()
    return response.json()["name"]


def get_playlist(access_token: str, playlist_id: str) -> dict:
    """A playlist's ID, name and images, without its songs."""
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/playlists/{playlist_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"fields": "id,name,images"},
    )
    response.raise_for_status()
    return response.json()


def _is_track(item: dict | None, entry: dict) -> bool:
    return bool(item) and not entry.get("is_local") and item.get("type") == "track"


def _all_pages(access_token: str, url: str, item_key: str, pause: float, max_tracks: int | None = None) -> list[dict]:
    """Every song across all pages of a list, with when it was added, one request at a time (pause seconds apart)."""
    headers = {"Authorization": f"Bearer {access_token}"}
    tracks: list[dict] = []
    params: dict | None = {"limit": 50}
    while url:
        for attempt in range(PAGE_ATTEMPTS):
            response = httpx.get(url, headers=headers, params=params)
            if response.status_code < 500:
                break
            time.sleep(attempt)  # one bad response shouldn't throw away a list of dozens of pages
        response.raise_for_status()
        page = response.json()
        tracks.extend(
            {**entry[item_key], "added_at": entry.get("added_at")} for entry in page["items"] if _is_track(entry.get(item_key), entry)
        )
        url, params = page.get("next"), None
        if max_tracks and len(tracks) >= max_tracks:
            return tracks[:max_tracks]
        if url and pause:
            time.sleep(pause)
    return tracks


def get_all_saved_tracks(access_token: str, pause: float = 0.0) -> list[dict]:
    """The user's whole Liked Songs list."""
    return _all_pages(access_token, f"{SPOTIFY_API_BASE}/me/tracks", "track", pause)


def get_all_playlist_tracks(access_token: str, playlist_id: str, pause: float = 0.0, max_tracks: int | None = None) -> list[dict]:
    """Every song in a playlist the user owns or that is public, or the first max_tracks."""
    return _all_pages(access_token, f"{SPOTIFY_API_BASE}/playlists/{playlist_id}/items", "item", pause, max_tracks)
