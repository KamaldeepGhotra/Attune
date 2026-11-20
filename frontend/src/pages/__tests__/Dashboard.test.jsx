import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { mockFetch } from "../../testUtils/mockFetch";
import Dashboard from "../Dashboard";

const NEW_TRACK = {
  id: "1",
  name: "Would That I",
  artists: [{ name: "Hozier" }],
  album: { images: [{ url: "https://example.com/art.jpg" }] },
  external_urls: { spotify: "https://open.spotify.com/track/1" },
  uri: "spotify:track:1",
  reason: "Soulful acoustic vibe like Noah Kahan",
};

const OTHER_TRACK = { ...NEW_TRACK, id: "2", name: "Cherry Wine", uri: "spotify:track:2" };

const PLAYLISTS = [
  { id: "p1", name: "Gym", image_url: null, track_count: 4 },
  { id: "p2", name: "Car", image_url: null, track_count: 40 },
];

function postCalls(fetchMock) {
  return fetchMock.mock.calls
    .filter(([, options]) => options?.method === "POST")
    .map(([url, options]) => ({ path: new URL(url).pathname, body: JSON.parse(options.body) }));
}

function routesWith(extra = {}) {
  return {
    "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK, OTHER_TRACK] } },
    "GET /playlists": { status: 200, body: PLAYLISTS },
    "POST /playlists/p1/items": { status: 201, body: { status: "added" } },
    "POST /playlists/p2/items": { status: 201, body: { status: "added" } },
    ...extra,
  };
}

function addButtons() {
  return screen.getAllByRole("button", { name: "Add" });
}

function recommendationUrls(fetchMock) {
  return fetchMock.mock.calls.map(([url]) => url).filter((url) => url.includes("/recommendations"));
}

describe("Dashboard", () => {
  beforeEach(() => localStorage.clear());

  it("shows a loading state while recommendations are being found", () => {
    global.fetch = vi.fn(() => new Promise(() => {}));

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(screen.getByRole("status")).toHaveTextContent(/finding new songs/i);
  });

  it("renders each track with its reason and an Open in Spotify link", async () => {
    mockFetch({ "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } } });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(await screen.findByText("Would That I")).toBeInTheDocument();
    expect(screen.getByText("Hozier")).toBeInTheDocument();
    expect(screen.getByText(/soulful acoustic vibe like noah kahan/i)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /would that i/i })).toHaveAttribute("src", "https://example.com/art.jpg");
    fireEvent.click(screen.getByRole("button", { name: "More options for Would That I" }));
    const openLink = screen.getByRole("menuitem", { name: "Open in Spotify" });
    expect(openLink).toHaveAttribute("href", "https://open.spotify.com/track/1");
    expect(openLink).toHaveAttribute("target", "_blank");
    expect(screen.getByText(/1 new song/i)).toBeInTheDocument();
  });

  it("clicking album art plays the preview", async () => {
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
      "GET /previews": { status: 200, body: { url: "https://cdn.example/1.mp3" } },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Play preview of Would That I" }));

    await vi.waitFor(() =>
      expect(fetchMock.mock.calls.map(([url]) => url).find((url) => url.includes("/previews"))).toContain(
        "title=Would+That+I",
      ),
    );
    expect(await screen.findByRole("button", { name: "Pause preview of Would That I" })).toBeInTheDocument();
  });

  it("tells the user when it fell back to songs they already know", async () => {
    const knownTrack = { ...NEW_TRACK, reason: undefined };
    mockFetch({ "GET /recommendations": { status: 200, body: { source: "fallback", tracks: [knownTrack] } } });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(await screen.findByText(/songs you already know/i)).toBeInTheDocument();
  });

  it("asks for recommendations based on recent listening by default", async () => {
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");

    expect(recommendationUrls(fetchMock)[0]).toContain("based_on=recent");
  });

  it("re-fetches with the chosen vibe when Find songs is clicked", async () => {
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    fireEvent.click(screen.getByRole("button", { name: "chill" }));
    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    await vi.waitFor(() => expect(recommendationUrls(fetchMock)).toHaveLength(2));
    expect(recommendationUrls(fetchMock)[1]).toContain("mood=chill");
  });

  it("shows an error with a retry button that fetches again", async () => {
    let calls = 0;
    mockFetch({
      "GET /recommendations": () => {
        calls += 1;
        return calls === 1
          ? { status: 500, body: {} }
          : { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } };
      },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load/i);
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("Would That I")).toBeInTheDocument();
  });

  it("reports an expired session instead of showing an error", async () => {
    mockFetch({ "GET /recommendations": { status: 401, body: {} } });
    const onSessionExpired = vi.fn();

    render(<Dashboard refreshKey={0} onSessionExpired={onSessionExpired} />);

    await vi.waitFor(() => expect(onSessionExpired).toHaveBeenCalledOnce());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("fetches again when refreshKey changes", async () => {
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
    });

    const { rerender } = render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    rerender(<Dashboard refreshKey={1} onSessionExpired={() => {}} />);

    await vi.waitFor(() => expect(recommendationUrls(fetchMock)).toHaveLength(2));
  });

  it("Add sends the song to the chosen Add to playlist and shows Added", async () => {
    const fetchMock = mockFetch(routesWith());

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    const picker = screen.getByRole("combobox", { name: "Add to" });
    await screen.findByRole("option", { name: "Gym" });
    fireEvent.change(picker, { target: { value: "p1" } });
    fireEvent.click(addButtons()[0]);

    expect(await screen.findByRole("button", { name: "✓ Added" })).toBeDisabled();
    expect(postCalls(fetchMock)).toEqual([{ path: "/playlists/p1/items", body: { uri: "spotify:track:1" } }]);
    expect(localStorage.getItem("attune.addToPlaylist")).toBe("p1");
  });

  it("remembers the Add to playlist across visits", async () => {
    localStorage.setItem("attune.addToPlaylist", "p1");
    mockFetch(routesWith());

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");

    await vi.waitFor(() => expect(screen.getByRole("combobox", { name: "Add to" })).toHaveValue("p1"));
  });

  it("ignores a remembered playlist that no longer exists", async () => {
    localStorage.setItem("attune.addToPlaylist", "gone");
    const fetchMock = mockFetch(routesWith());

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    await screen.findByRole("option", { name: "Gym" });
    const picker = screen.getByRole("combobox", { name: "Add to" });
    expect(picker).toHaveValue("");

    fireEvent.click(addButtons()[0]);

    expect(picker).toHaveFocus();
    expect(postCalls(fetchMock)).toEqual([]);
  });

  it("adds to a different playlist from the menu", async () => {
    const fetchMock = mockFetch(routesWith());

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    await screen.findByRole("option", { name: "Gym" });
    fireEvent.click(screen.getByRole("button", { name: "More options for Would That I" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Add to Car" }));

    await vi.waitFor(() =>
      expect(postCalls(fetchMock)).toEqual([{ path: "/playlists/p2/items", body: { uri: "spotify:track:1" } }]),
    );
  });

  it("creates a new playlist and adds the song to it", async () => {
    const fetchMock = mockFetch(
      routesWith({
        "POST /playlists": { status: 201, body: { id: "p3", name: "Late Night", image_url: null, track_count: 0 } },
        "POST /playlists/p3/items": { status: 201, body: { status: "added" } },
      }),
    );

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    fireEvent.click(screen.getByRole("button", { name: "More options for Would That I" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "+ New playlist…" }));
    fireEvent.change(screen.getByRole("textbox", { name: "New playlist name" }), { target: { value: "Late Night" } });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));

    await vi.waitFor(() =>
      expect(postCalls(fetchMock)).toEqual([
        { path: "/playlists", body: { name: "Late Night" } },
        { path: "/playlists/p3/items", body: { uri: "spotify:track:1" } },
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "More options for Cherry Wine" }));
    expect(screen.getByRole("menuitem", { name: "Add to Late Night" })).toBeInTheDocument();
  });

  it("shows reconnect banner when Spotify forbids adding", async () => {
    mockFetch(routesWith({ "POST /playlists/p1/items": { status: 403, body: { detail: "reconnect" } } }));

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    await screen.findByRole("option", { name: "Gym" });
    fireEvent.change(screen.getByRole("combobox", { name: "Add to" }), { target: { value: "p1" } });
    fireEvent.click(addButtons()[0]);

    expect(await screen.findByText("Reconnect Spotify to add songs")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /reconnect/i }).getAttribute("href")).toMatch(/\/auth\/login$/);
    expect(addButtons()).toHaveLength(2);
  });

  it("adds the song only once when Add is clicked twice quickly", async () => {
    const fetchMock = mockFetch(routesWith());

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    await screen.findByRole("option", { name: "Gym" });
    fireEvent.change(screen.getByRole("combobox", { name: "Add to" }), { target: { value: "p1" } });
    const add = addButtons()[0];
    fireEvent.click(add);
    fireEvent.click(add);

    await screen.findByRole("button", { name: "✓ Added" });
    expect(postCalls(fetchMock)).toHaveLength(1);
  });

  it("stops the playing preview when a new search starts", async () => {
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    mockFetch(routesWith({ "GET /previews": { status: 200, body: { url: "https://cdn.example/1.mp3" } } }));

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Play preview of Would That I" }));
    await screen.findByRole("button", { name: "Pause preview of Would That I" });
    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    expect(await screen.findByRole("button", { name: "Play preview of Would That I" })).toBeInTheDocument();
  });

  it("says so when creating a playlist from the Add to picker fails", async () => {
    mockFetch(routesWith({ "POST /playlists": { status: 500, body: {} } }));

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    await screen.findByRole("option", { name: "Gym" });
    fireEvent.change(screen.getByRole("combobox", { name: "Add to" }), { target: { value: "__new__" } });
    fireEvent.change(screen.getByRole("textbox", { name: "New playlist name" }), { target: { value: "Late Night" } });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));

    expect(await screen.findByText("Couldn't create the playlist. Try again.")).toBeInTheDocument();
  });
});
