// Empty in the hosted build, where the API serves this page itself.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(status) {
    super(`Request failed with status ${status}`);
    this.status = status;
  }
}

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, { credentials: "include", ...options });
  if (!response.ok) {
    throw new ApiError(response.status);
  }
  return response.status === 204 ? null : response.json();
}

export function getLoginUrl() {
  return `${API_BASE_URL}/auth/login`;
}

export function fetchMe() {
  return request("/me");
}

export function fetchFeed(query = {}) {
  const params = new URLSearchParams(Object.entries(query).filter(([, value]) => value));
  return request(`/feed?${params}`);
}

export function sendFeedback(track, action, playlistId) {
  return request("/feedback", {
    method: "POST",
    keepalive: true, // still sent if the page is closing
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      track_id: track.id,
      action,
      playlist_id: playlistId || null,
    }),
  });
}

export function sendSeen(trackIds) {
  return request("/feed/seen", {
    method: "POST",
    keepalive: true, // still sent if the page is closing
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ track_ids: trackIds }),
  });
}

export function fetchLibraryStatus() {
  return request("/library/status");
}

export function fetchPlaylists() {
  return request("/playlists");
}

export function fetchPreview(track) {
  const params = new URLSearchParams({ title: track.name, artist: track.artists?.[0]?.name ?? "" });
  if (track.external_ids?.isrc) params.set("isrc", track.external_ids.isrc);
  return request(`/previews?${params}`);
}

function postJson(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Songs from the feed may not have a Spotify ID yet; the server then finds the song on Spotify by title and artist.
export function addToPlaylist(playlistId, track) {
  const body = track.uri
    ? { uri: track.uri }
    : { track_id: track.id, title: track.name, artist: track.artists?.[0]?.name ?? "" };
  return postJson(`/playlists/${encodeURIComponent(playlistId)}/items`, body);
}

export function createPlaylist(name) {
  return postJson("/playlists", { name });
}

// Use Attune from links to public playlists, without a Spotify login.
export function startAsGuest(links) {
  return postJson("/guest", { links });
}

export function logout() {
  return request("/auth/logout", { method: "POST" });
}
