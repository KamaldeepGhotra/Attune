import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { mockFetch } from "../testUtils/mockFetch";

const ME = { status: 200, body: { display_name: "Kam", image_url: null } };
const PLAYLISTS = { status: 200, body: [{ id: "p1", name: "Gym", image_url: null, track_count: 4 }] };
const LIBRARY = { status: 200, body: { status: "done", songs: 10, finished_at: null } };
const song = (id, name) => ({ id, name, uri: `spotify:track:${id}`, artists: [{ name: "Sam Barber" }], album: { images: [] }, tags: [] });
const FEED = { status: 200, body: { tracks: [song("1", "Straight and Narrow"), song("2", "Indigo")], notice: null, exhausted: false } };

function feedQueries(fetchMock) {
  return fetchMock.mock.calls
    .map(([url]) => new URL(url))
    .filter((url) => url.pathname === "/feed")
    .map((url) => Object.fromEntries(url.searchParams));
}

function loggedIn(extra = {}) {
  return mockFetch({ "GET /me": ME, "GET /playlists": PLAYLISTS, "GET /feed": FEED, "GET /library/status": LIBRARY, ...extra });
}

describe("App", () => {
  beforeEach(() => {
    localStorage.clear();
    window.scrollTo = vi.fn();
  });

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

    fireEvent.click(await screen.findByRole("button", { name: /^Gym/ }));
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

  it("keeps each tab's songs and the vibe description when switching tabs", async () => {
    const fetchMock = loggedIn();
    render(<App />);
    await screen.findByText("Straight and Narrow");
    fireEvent.click(screen.getByRole("tab", { name: "Find a vibe" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Describe the vibe" }), { target: { value: "rainy day" } });
    await screen.findByText("Straight and Narrow", {}, { timeout: 2000 });

    fireEvent.click(screen.getByRole("tab", { name: "For You" }));
    expect(screen.getByText("Straight and Narrow")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Find a vibe" }));

    expect(screen.getByRole("textbox", { name: "Describe the vibe" })).toHaveValue("rainy day");
    expect(screen.getByText("Straight and Narrow")).toBeInTheDocument();
    expect(feedQueries(fetchMock)).toHaveLength(2);
  });

  it("choosing whose songs to show refetches, and is remembered on every tab", async () => {
    const fetchMock = loggedIn();
    render(<App />);
    await screen.findByText("Straight and Narrow");
    expect(feedQueries(fetchMock)[0]).toMatchObject({ source: "both" });

    fireEvent.click(screen.getByRole("button", { name: "New artists" }));

    await waitFor(() => expect(feedQueries(fetchMock).at(-1)).toMatchObject({ source: "new", discovery: "mix" }), { timeout: 2000 });
    expect(localStorage.getItem("attune.source")).toBe("new");
    fireEvent.click(screen.getByRole("tab", { name: "Grow a playlist" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Gym/ }));
    expect(screen.getByRole("button", { name: "New artists" })).toHaveAttribute("aria-pressed", "true");
  });

  it("offers Try again, not Login, when the server can't be reached", async () => {
    mockFetch({ "GET /me": { status: 502, body: {} } });
    render(<App />);
    const retry = await screen.findByRole("button", { name: "Try again" });
    expect(screen.queryByRole("link", { name: /connect spotify/i })).not.toBeInTheDocument();
    loggedIn();

    fireEvent.click(retry);

    expect(await screen.findByText("Straight and Narrow")).toBeInTheDocument();
  });

  it("says playlists couldn't load, and tries again", async () => {
    localStorage.setItem("attune.tab", "playlist");
    loggedIn({ "GET /playlists": { status: 503, body: {} } });
    render(<App />);
    const retry = await screen.findByRole("button", { name: "Try again" });
    loggedIn();

    fireEvent.click(retry);

    expect(await screen.findByRole("button", { name: /^Gym/ })).toBeInTheDocument();
  });

  it("returns to where each tab was scrolled", async () => {
    loggedIn();
    render(<App />);
    await screen.findByText("Straight and Narrow");
    window.scrollY = 900;
    fireEvent.click(screen.getByRole("tab", { name: "Find a vibe" }));
    expect(window.scrollTo).toHaveBeenLastCalledWith(0, 0);
    window.scrollY = 0;

    fireEvent.click(screen.getByRole("tab", { name: "For You" }));

    expect(window.scrollTo).toHaveBeenLastCalledWith(0, 900);
  });

  it("Enter searches for the vibe straight away", async () => {
    const fetchMock = loggedIn();
    localStorage.setItem("attune.tab", "vibe");
    render(<App />);
    const input = await screen.findByRole("textbox", { name: "Describe the vibe" });
    fireEvent.change(input, { target: { value: "rainy day" } });

    fireEvent.submit(input);

    await waitFor(() => expect(feedQueries(fetchMock)[0]).toMatchObject({ vibe: "rainy day" }), { timeout: 600 });
  });

  it("says so while it is still reading the library", async () => {
    loggedIn({ "GET /library/status": { status: 200, body: { status: "running", songs: 0, finished_at: null } } });

    render(<App />);

    expect(await screen.findByText(/Reading your Spotify library/)).toBeInTheDocument();
  });

  it("says when connecting to Spotify didn't work", async () => {
    window.history.replaceState(null, "", "/?login=failed");
    mockFetch({ "GET /me": { status: 401, body: {} } });

    render(<App />);

    expect(await screen.findByText(/Spotify wasn't connected/)).toBeInTheDocument();
    window.history.replaceState(null, "", "/");
  });

  it("For You is based on the last year unless another period is chosen", async () => {
    const fetchMock = loggedIn();
    render(<App />);
    await screen.findByText("Straight and Narrow");
    expect(feedQueries(fetchMock)[0]).toMatchObject({ period: "year" });

    fireEvent.click(screen.getByRole("button", { name: "All time" }));

    await waitFor(() => expect(feedQueries(fetchMock).at(-1)).toMatchObject({ period: "all" }), { timeout: 2000 });
    expect(localStorage.getItem("attune.period")).toBe("all");
  });

  it("a guest likes songs instead of adding them, and the song stays with a Spotify link", async () => {
    const fetchMock = loggedIn({ "GET /me": { status: 200, body: { display_name: "Guest", image_url: null, guest: true } }, "POST /feedback": { status: 204 } });
    render(<App />);
    await screen.findByText("Straight and Narrow");

    expect(screen.queryByText("Add to")).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Like" })[0]);

    expect(await screen.findByRole("button", { name: "Liked" })).toBeDisabled();
    expect(screen.getByText("Straight and Narrow")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Straight and Narrow in Spotify" })).toHaveAttribute("href", expect.stringContaining("open.spotify.com"));
    const feedback = fetchMock.mock.calls.find(([url]) => url.endsWith("/feedback"));
    expect(JSON.parse(feedback[1].body)).toEqual({ track_id: "1", action: "added", playlist_id: null });
  });
});
