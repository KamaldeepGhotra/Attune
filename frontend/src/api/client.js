const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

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
  return response.json();
}

export function getLoginUrl() {
  return `${API_BASE_URL}/auth/login`;
}

export function fetchMe() {
  return request("/me");
}

export function fetchRecommendations(query = {}) {
  const params = new URLSearchParams(Object.entries(query).filter(([, value]) => value));
  return request(`/recommendations?${params}`);
}

export function fetchPlaylists() {
  return request("/playlists");
}

export function logout() {
  return request("/auth/logout", { method: "POST" });
}
