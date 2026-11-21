import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { mockFetch } from "../testUtils/mockFetch";

const ME = { status: 200, body: { display_name: "Kam", image_url: null } };
const PLAYLISTS = { status: 200, body: [{ id: "p1", name: "Gym", image_url: null, track_count: 4 }] };
const song = (id, name) => ({ id, name, uri: `spotify:track:${id}`, artists: [{ name: "Sam Barber" }], album: { images: [] }, tags: [] });
const FEED = { status: 200, body: { tracks: [song("1", "Straight and Narrow"), song("2", "Indigo")], notice: null, exhausted: false } };

function feedQueries(fetchMock) {
  return fetchMock.mock.calls
    .map(([url]) => new URL(url))
    .filter((url) => url.pathname === "/feed")
    .map((url) => Object.fromEntries(url.searchParams));
}

function loggedIn(extra = {}) {
  return mockFetch({ "GET /me": ME, "GET /playlists": PLAYLISTS, "GET /feed": FEED, ...extra });
}

describe("App", () => {
  beforeEach(() => localStorage.clear());

  it("renders Login when the user is not authenticated", async () => {
    mockFetch({ "GET /me": { status: 401, body: {} } });

    render(<App />);

    expect(await screen.findByRole("link", { name: /connect spotify/i })).toBeInTheDocument();
  });

  it("checks login with /me before anything else", async () => {
    const fetchMock = mockFetch({ "GET /me": { status: 401, body: {} } });

    render(<App />);
    await screen.findByRole("link", { name: /connect spotify/i });

    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("renders For You by default and switches tabs", async () => {
    const fetchMock = loggedIn();

    render(<App />);

    expect(await screen.findByText("Straight and Narrow")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "For You" })).toHaveAttribute("aria-selected", "true");
    expect(feedQueries(fetchMock)[0]).toMatchObject({ tab: "for_you", discovery: "mix" });

    fireEvent.click(screen.getByRole("tab", { name: "Find a vibe" }));

    expect(screen.getByRole("tab", { name: "Find a vibe" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Describe a vibe or pick a mood")).toBeInTheDocument();
    expect(localStorage.getItem("attune.tab")).toBe("vibe");
  });

  it("remembers the last tab", async () => {
    localStorage.setItem("attune.tab", "playlist");
    loggedIn();

    render(<App />);

    expect(await screen.findByRole("tab", { name: "Grow a playlist" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Pick a playlist to grow")).toBeInTheDocument();
  });

  it("changing Discovery refetches with that level", async () => {
    const fetchMock = loggedIn();
    render(<App />);
    await screen.findByText("Straight and Narrow");

    fireEvent.click(screen.getByRole("button", { name: "Hidden gems" }));

    expect(screen.getByRole("button", { name: "Hidden gems" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(feedQueries(fetchMock).at(-1)).toMatchObject({ discovery: "hidden" }), { timeout: 2000 });
    expect(localStorage.getItem("attune.discovery")).toBe("hidden");
  });

  it("Grow a playlist asks for a playlist, then grows it and adds into it", async () => {
    const fetchMock = loggedIn({ "POST /playlists/p1/items": { status: 201, body: { status: "added" } } });
    localStorage.setItem("attune.tab", "playlist");
    render(<App />);

    fireEvent.change(await screen.findByRole("combobox", { name: "Playlist to grow" }), { target: { value: "p1" } });
    await screen.findByText("Straight and Narrow");
    fireEvent.click(screen.getAllByRole("button", { name: "Add" })[0]);

    expect(feedQueries(fetchMock).at(-1)).toMatchObject({ tab: "playlist", playlist_id: "p1" });
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url, options]) => options?.method === "POST" && url.endsWith("/playlists/p1/items"))).toBe(true),
    );
  });

  it("Find a vibe waits for input, then debounces text into the vibe param", async () => {
    const fetchMock = loggedIn();
    localStorage.setItem("attune.tab", "vibe");
    render(<App />);

    fireEvent.change(await screen.findByRole("textbox", { name: "Describe the vibe" }), { target: { value: "rainy day" } });
    expect(feedQueries(fetchMock)).toHaveLength(0);

    await waitFor(() => expect(feedQueries(fetchMock)[0]).toMatchObject({ tab: "vibe", vibe: "rainy day" }), { timeout: 2000 });
    expect(await screen.findByText("Straight and Narrow")).toBeInTheDocument();
  });

  it("Find a vibe ignores descriptions shorter than 3 characters", async () => {
    const fetchMock = loggedIn();
    localStorage.setItem("attune.tab", "vibe");
    render(<App />);

    fireEvent.change(await screen.findByRole("textbox", { name: "Describe the vibe" }), { target: { value: "ha" } });
    await new Promise((resolve) => setTimeout(resolve, 1500));

    expect(feedQueries(fetchMock)).toHaveLength(0);
    expect(screen.getByText("Describe a vibe or pick a mood")).toBeInTheDocument();
  });

  it("the player bar's Next plays the next song", async () => {
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    loggedIn({ "GET /previews": { status: 200, body: { url: "https://cdn/x.mp3" } } });
    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "Play preview of Straight and Narrow" }));
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));

    expect(await screen.findByRole("button", { name: "Pause preview of Indigo" })).toBeInTheDocument();
  });

  it("returns to Login after logging out from the profile menu", async () => {
    loggedIn({ "POST /auth/logout": { status: 200, body: { status: "logged_out" } } });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Kam" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Log out" }));

    expect(await screen.findByRole("link", { name: /connect spotify/i })).toBeInTheDocument();
  });

  it("returns to Login when the Spotify session has expired", async () => {
    loggedIn({ "GET /feed": { status: 401, body: {} } });

    render(<App />);

    expect(await screen.findByRole("link", { name: /connect spotify/i })).toBeInTheDocument();
  });
});
