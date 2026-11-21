import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { mockFetch } from "../../testUtils/mockFetch";
import usePlaylists from "../usePlaylists";

const PLAYLISTS = [
  { id: "p1", name: "Gym", image_url: null, track_count: 4 },
  { id: "p2", name: "Car", image_url: null, track_count: 40 },
];
const TRACK = { id: "1", name: "Would That I", uri: "spotify:track:1" };

function routes(extra = {}) {
  return {
    "GET /playlists": { status: 200, body: PLAYLISTS },
    "POST /playlists/p1/items": { status: 201, body: { status: "added" } },
    ...extra,
  };
}

function posts(fetchMock) {
  return fetchMock.mock.calls.filter(([, options]) => options?.method === "POST").map(([url]) => new URL(url).pathname);
}

async function renderLoaded(onSessionExpired = () => {}) {
  const hook = renderHook(() => usePlaylists(onSessionExpired));
  await waitFor(() => expect(hook.result.current.playlists).toEqual(PLAYLISTS));
  return hook;
}

describe("usePlaylists", () => {
  beforeEach(() => localStorage.clear());

  it("restores the remembered Add to playlist", async () => {
    localStorage.setItem("attune.addToPlaylist", "p2");
    mockFetch(routes());

    const { result } = await renderLoaded();

    expect(result.current.addToId).toBe("p2");
  });

  it("ignores a remembered playlist that no longer exists", async () => {
    localStorage.setItem("attune.addToPlaylist", "gone");
    mockFetch(routes());

    const { result } = await renderLoaded();

    expect(result.current.addToId).toBe("");
  });

  it("adds a song once even when asked twice quickly", async () => {
    const fetchMock = mockFetch(routes());
    const { result } = await renderLoaded();

    act(() => {
      result.current.add(TRACK, "p1");
      result.current.add(TRACK, "p1");
    });

    await waitFor(() => expect(result.current.isAdded(TRACK.id, "p1")).toBe(true));
    expect(posts(fetchMock)).toEqual(["/playlists/p1/items"]);
  });

  it("add resolves true on success", async () => {
    mockFetch(routes());
    const { result } = await renderLoaded();

    let outcome;
    await act(async () => {
      outcome = await result.current.add(TRACK, "p1");
    });

    expect(outcome).toBe(true);
  });

  it("asks to reconnect when Spotify forbids adding", async () => {
    mockFetch(routes({ "POST /playlists/p1/items": { status: 403, body: { detail: "reconnect" } } }));
    const { result } = await renderLoaded();

    let outcome;
    await act(async () => {
      outcome = await result.current.add(TRACK, "p1");
    });

    expect(outcome).toBe(false);
    expect(result.current.needsReconnect).toBe(true);
    expect(result.current.isAdded(TRACK.id, "p1")).toBe(false);
  });

  it("creating a playlist appends it", async () => {
    mockFetch(routes({ "POST /playlists": { status: 201, body: { id: "p3", name: "Late Night", image_url: null, track_count: 0 } } }));
    const { result } = await renderLoaded();

    await act(async () => {
      await result.current.create("Late Night");
    });

    expect(result.current.playlists.map((playlist) => playlist.name)).toEqual(["Gym", "Car", "Late Night"]);
  });

  it("flags a failed playlist creation", async () => {
    mockFetch(routes({ "POST /playlists": { status: 500, body: {} } }));
    const { result } = await renderLoaded();

    await act(async () => {
      await result.current.create("Late Night");
    });

    expect(result.current.createFailed).toBe(true);
  });

  it("reports an expired session", async () => {
    mockFetch(routes({ "POST /playlists/p1/items": { status: 401, body: {} } }));
    const onSessionExpired = vi.fn();
    const { result } = await renderLoaded(onSessionExpired);

    await act(async () => {
      await result.current.add(TRACK, "p1");
    });

    expect(onSessionExpired).toHaveBeenCalledOnce();
  });

  it("adds a song without a Spotify ID by title and artist", async () => {
    const fetchMock = mockFetch(routes());
    const { result } = await renderLoaded();
    const deezerOnly = { id: "dz:99", name: "Indigo", uri: null, artists: [{ name: "Sam Barber" }] };

    await act(async () => {
      await result.current.add(deezerOnly, "p1");
    });

    const [, options] = fetchMock.mock.calls.find(([, o]) => o?.method === "POST");
    expect(JSON.parse(options.body)).toEqual({ track_id: "dz:99", title: "Indigo", artist: "Sam Barber" });
  });

  it("explains when Spotify is busy or doesn't have the song", async () => {
    mockFetch(
      routes({
        "POST /playlists/p1/items": { status: 503, body: { detail: "spotify_busy" } },
        "POST /playlists/p2/items": { status: 404, body: { detail: "not_on_spotify" } },
      }),
    );
    const { result } = await renderLoaded();

    await act(async () => {
      await result.current.add(TRACK, "p1");
      await result.current.add({ ...TRACK, id: "2" }, "p2");
    });

    expect(result.current.addError(TRACK.id)).toBe("Spotify is busy right now. Try again in a few minutes.");
    expect(result.current.addError("2")).toBe("Couldn't find this song on Spotify.");
  });
});
