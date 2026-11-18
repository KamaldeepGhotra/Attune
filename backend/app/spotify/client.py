import httpx

SPOTIFY_API_BASE = "https://api.spotify.com/v1"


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
    response = httpx.get(
        f"{SPOTIFY_API_BASE}/me/playlists",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"limit": 50},
    )
    response.raise_for_status()
    return response.json()["items"]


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