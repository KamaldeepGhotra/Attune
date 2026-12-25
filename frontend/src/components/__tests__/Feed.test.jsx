import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import usePlaylists from "../../hooks/usePlaylists";
import { PlayerProvider } from "../../player/PlayerContext";
import Feed from "../Feed";

const track = (id, name) => ({
  id,
  name,
  uri: `spotify:track:${id}`,
  artists: [{ name: `Artist ${id}` }],
  album: { images: [] },
  reason: `Fans of Zach Bryan also listen to Artist ${id}`,
  tags: [],
});
const PLAYLISTS = [{ id: "p1", name: "Gym", image_url: null, track_count: 4 }];

let observerCallback;
let observers = [];
let observersCreated = 0;

function server({ feedPages, extra = {} }) {
  const calls = [];
  global.fetch = vi.fn((url, options = {}) => {
    const parsed = new URL(url);
    const key = `${options.method || "GET"} ${parsed.pathname}`;
    calls.push({ key, query: Object.fromEntries(parsed.searchParams), body: options.body && JSON.parse(options.body) });
    let response;
    if (key === "GET /feed") response = { status: 200, body: feedPages.shift() ?? { tracks: [], notice: null, exhausted: true } };
    else if (key === "GET /playlists") response = { status: 200, body: PLAYLISTS };
    else if (key === "POST /feedback" || key === "POST /feed/seen") response = { status: 204 };
    else response = extra[key] ?? { status: 201, body: { status: "added" } };
    return Promise.resolve({ ok: response.status < 400, status: response.status, json: async () => response.body });
  });
  return calls;
}

function Harness({ addToId = "p1", onFindVibe }) {
  const playlistsApi = usePlaylists(() => {});
  return (
    <Feed
      params={{ tab: "for_you", discovery: "mix" }}
      addToId={addToId}
      playlistsApi={playlistsApi}
      onSessionExpired={() => {}}
      onFindVibe={onFindVibe}
    />
  );
}

function renderFeed(props) {
  return render(
    <PlayerProvider>
      <Harness {...props} />
    </PlayerProvider>,
  );
}

const page = (...tracks) => ({ tracks, notice: null, exhausted: false });

describe("Feed", () => {
  beforeEach(() => {
    observerCallback = undefined;
    observers = [];
    global.IntersectionObserver = class {
      constructor(callback) {
        observerCallback = callback;
        observersCreated += 1;
        this.callback = callback;
        this.targets = [];
        observers.push(this);
      }
      observe(target) {
        this.targets.push(target);
      }
      disconnect() {}
    };
  });

  it("adding a song replaces it", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo"), track("2", "Jailbreak")), page(track("3", "Moon"))] });
    renderFeed();
    await screen.findByText("Indigo");

    fireEvent.click(screen.getAllByRole("button", { name: "Add" })[0]);

    expect(await screen.findByText("Moon")).toBeInTheDocument();
    expect(screen.queryByText("Indigo")).not.toBeInTheDocument();
    expect(calls.find((call) => call.key === "POST /playlists/p1/items").body).toEqual({ uri: "spotify:track:1" });
  });

  it("Not for me replaces the row and sends feedback once the feed closes", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo")), page(track("3", "Moon"))] });
    const { unmount } = renderFeed();
    await screen.findByText("Indigo");

    fireEvent.click(screen.getByRole("button", { name: "Not for me" }));

    expect(await screen.findByText("Moon")).toBeInTheDocument();
    expect(calls.some((call) => call.key === "POST /feedback")).toBe(false);
    unmount();
    expect(calls.find((call) => call.key === "POST /feedback").body).toMatchObject({ track_id: "1", action: "rejected" });
  });

  it("sends Not for me feedback when the time to undo runs out", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo")), page(track("3", "Moon"))] });
    renderFeed();
    await screen.findByText("Indigo");
    vi.useFakeTimers();
    try {
      fireEvent.click(screen.getByRole("button", { name: "Not for me" }));
      await act(() => vi.advanceTimersByTimeAsync(6000));
    } finally {
      vi.useRealTimers();
    }

    expect(calls.filter((call) => call.key === "POST /feedback")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("Undo puts the song back where it was and sends no feedback", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo"), track("2", "Jailbreak")), page(track("3", "Moon"))] });
    const { unmount } = renderFeed();
    await screen.findByText("Indigo");
    fireEvent.click(screen.getAllByRole("button", { name: "Not for me" })[0]);
    await screen.findByText("Moon");

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));

    const rows = screen.getAllByRole("button", { name: /Play preview of/ }).map((button) => button.getAttribute("aria-label"));
    expect(rows).toEqual(["Play preview of Indigo", "Play preview of Moon", "Play preview of Jailbreak"]);
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
    unmount();
    expect(calls.some((call) => call.key === "POST /feedback")).toBe(false);
  });

  it("reports only the songs that were on screen as seen", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo"), track("2", "Jailbreak"))] });
    const { unmount } = renderFeed();
    const row = (await screen.findByText("Indigo")).closest("li");
    const rowObserver = observers.findLast((observer) => observer.targets.includes(row));

    rowObserver.callback([
      { target: row, isIntersecting: true },
      { target: screen.getByText("Jailbreak").closest("li"), isIntersecting: false },
    ]);
    unmount();

    expect(calls.filter((call) => call.key === "POST /feed/seen").map((call) => call.body)).toEqual([{ track_ids: ["1"] }]);
  });

  it("offers Try again when loading more songs fails", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo"))] });
    renderFeed();
    await screen.findByText("Indigo");
    const working = global.fetch;
    global.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 500, json: async () => ({}) }));
    observerCallback([{ isIntersecting: true }]);
    const retry = await screen.findByRole("button", { name: "Try again" });
    expect(screen.getByText("Indigo")).toBeInTheDocument();
    global.fetch = working;

    fireEvent.click(retry);

    await waitFor(() => expect(calls.filter((call) => call.key === "GET /feed")).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument());
  });

  it("Add with no playlist chosen asks which one, uses it, and remembers it", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo")), page(track("3", "Moon"))] });
    renderFeed({ addToId: "" });
    await screen.findByText("Indigo");

    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Add to Gym" }));

    expect(await screen.findByText("Added to Gym")).toBeInTheDocument();
    expect(calls.some((call) => call.key === "POST /playlists/p1/items")).toBe(true);
    expect(localStorage.getItem("attune.addToPlaylist")).toBe("p1");
  });

  it("Not for me on the playing song moves on to the next one", async () => {
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    server({
      feedPages: [page(track("1", "Indigo"), track("2", "Jailbreak")), page(track("3", "Moon"))],
      extra: { "GET /previews": { status: 200, body: { url: "https://cdn/x.mp3" } } },
    });
    renderFeed();
    fireEvent.click(await screen.findByRole("button", { name: "Play preview of Indigo" }));
    await screen.findByRole("button", { name: "Pause preview of Indigo" });

    fireEvent.click(screen.getAllByRole("button", { name: "Not for me" })[0]);

    expect(await screen.findByRole("button", { name: "Pause preview of Jailbreak" })).toBeInTheDocument();
  });

  it("shows the exhausted message", async () => {
    server({ feedPages: [{ tracks: [], notice: null, exhausted: true }] });
    renderFeed();

    expect(
      await screen.findByText("You've reached the end of new songs for these settings. Try another Show or Discovery setting."),
    ).toBeInTheDocument();
  });

  it("shows notice strip", async () => {
    server({ feedPages: [{ tracks: [track("1", "Indigo")], notice: "Heads up", exhausted: false }] });
    renderFeed();

    expect(await screen.findByText("Heads up")).toBeInTheDocument();
  });

  it("scrolling to the end loads more", async () => {
    const calls = server({ feedPages: [page(track("1", "Indigo")), page(track("2", "Jailbreak"))] });
    renderFeed();
    await screen.findByText("Indigo");

    observerCallback([{ isIntersecting: true }]);

    expect(await screen.findByText("Jailbreak")).toBeInTheDocument();
    expect(calls.filter((call) => call.key === "GET /feed")).toHaveLength(2);
  });

  it("shows the reconnect banner when Spotify forbids adding", async () => {
    server({
      feedPages: [page(track("1", "Indigo"))],
      extra: { "POST /playlists/p1/items": { status: 403, body: { detail: "reconnect" } } },
    });
    renderFeed();
    await screen.findByText("Indigo");

    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByText("Reconnect Spotify to add songs")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Indigo")).toBeInTheDocument());
  });

  it("shows an error with Try again", async () => {
    let failed = false;
    global.fetch = vi.fn((url) => {
      if (new URL(url).pathname === "/feed" && !failed) {
        failed = true;
        return Promise.resolve({ ok: false, status: 500, json: async () => ({}) });
      }
      const body = new URL(url).pathname === "/feed" ? page(track("1", "Indigo")) : [];
      return Promise.resolve({ ok: true, status: 200, json: async () => body });
    });
    renderFeed();

    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByText("Indigo")).toBeInTheDocument();
  });

  it("a preview keeps playing after it starts", async () => {
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    server({ feedPages: [page(track("1", "Indigo"))], extra: { "GET /previews": { status: 200, body: { url: "https://cdn/x.mp3" } } } });
    renderFeed();

    fireEvent.click(await screen.findByRole("button", { name: "Play preview of Indigo" }));

    expect(await screen.findByRole("button", { name: "Pause preview of Indigo" })).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByRole("button", { name: "Pause preview of Indigo" })).toBeInTheDocument();
  });

  it("points to Find a vibe when there's no listening history to start from", async () => {
    server({ feedPages: [{ tracks: [], notice: null, exhausted: true, no_seeds: true }] });
    const onFindVibe = vi.fn();
    renderFeed({ onFindVibe });

    fireEvent.click(await screen.findByRole("button", { name: "Try Find a vibe" }));

    expect(onFindVibe).toHaveBeenCalledOnce();
    expect(screen.queryByText(/reached the end/)).not.toBeInTheDocument();
  });

  it("re-arms scroll loading after more songs arrive", async () => {
    server({ feedPages: [page(track("1", "Indigo")), page(track("2", "Jailbreak"))] });
    renderFeed();
    await screen.findByText("Indigo");
    const before = observersCreated;

    observerCallback([{ isIntersecting: true }]);
    await screen.findByText("Jailbreak");

    expect(observersCreated).toBeGreaterThan(before);
  });

  it("says Spotify is busy instead of showing an error or the end of the list", async () => {
    global.fetch = vi.fn((url) =>
      new URL(url).pathname === "/feed"
        ? Promise.resolve({ ok: false, status: 503, json: async () => ({ detail: "spotify_busy" }) })
        : Promise.resolve({ ok: true, status: 200, json: async () => [] }),
    );
    renderFeed();

    expect(await screen.findByText("Spotify is limiting requests right now. Try again in a few minutes.")).toBeInTheDocument();
    expect(screen.queryByText(/reached the end/)).not.toBeInTheDocument();
  });
});
