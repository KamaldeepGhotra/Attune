import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { mockFetch } from "../../testUtils/mockFetch";
import usePreviewPlayer from "../usePreviewPlayer";

const TRACK = { id: "1", name: "Would That I", artists: [{ name: "Hozier" }], external_ids: { isrc: "X1" } };

function jsonResponse(body) {
  return { ok: true, status: 200, json: async () => body };
}

describe("usePreviewPlayer", () => {
  let played;

  beforeEach(() => {
    played = [];
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockImplementation(function play() {
      played.push(this.src);
      return Promise.resolve();
    });
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  });

  it("toggle starts playing a track once its preview URL arrives", async () => {
    mockFetch({ "GET /previews": { status: 200, body: { url: "https://cdn.example/1.mp3" } } });
    const { result } = renderHook(() => usePreviewPlayer());

    act(() => result.current.toggle(TRACK));

    await waitFor(() => expect(result.current.playingId).toBe("1"));
    expect(played).toEqual(["https://cdn.example/1.mp3"]);
  });

  it("toggle on the playing track pauses it", async () => {
    mockFetch({ "GET /previews": { status: 200, body: { url: "https://cdn.example/1.mp3" } } });
    const { result } = renderHook(() => usePreviewPlayer());
    act(() => result.current.toggle(TRACK));
    await waitFor(() => expect(result.current.playingId).toBe("1"));

    act(() => result.current.toggle(TRACK));

    expect(result.current.playingId).toBeNull();
    expect(window.HTMLMediaElement.prototype.pause).toHaveBeenCalled();
  });

  it("a track with no preview is marked unavailable and does not play", async () => {
    mockFetch({ "GET /previews": { status: 200, body: { url: null } } });
    const { result } = renderHook(() => usePreviewPlayer());

    act(() => result.current.toggle(TRACK));

    await waitFor(() => expect(result.current.isUnavailable("1")).toBe(true));
    expect(result.current.playingId).toBeNull();
    expect(result.current.loadingId).toBeNull();
    expect(played).toEqual([]);
  });

  it("switching tracks while the first is loading plays only the second", async () => {
    let resolveFirst;
    global.fetch = vi.fn((url) => {
      if (new URL(url).searchParams.get("title") === "A") {
        return new Promise((resolve) => {
          resolveFirst = () => resolve(jsonResponse({ url: "https://cdn.example/a.mp3" }));
        });
      }
      return Promise.resolve(jsonResponse({ url: "https://cdn.example/b.mp3" }));
    });
    const { result } = renderHook(() => usePreviewPlayer());

    act(() => result.current.toggle({ ...TRACK, id: "A", name: "A" }));
    act(() => result.current.toggle({ ...TRACK, id: "B", name: "B" }));
    await waitFor(() => expect(result.current.playingId).toBe("B"));
    await act(async () => resolveFirst());

    expect(result.current.playingId).toBe("B");
    expect(played).toEqual(["https://cdn.example/b.mp3"]);
  });

  it("does not start a preview that finishes loading after the page is gone", async () => {
    let resolvePreview;
    global.fetch = vi.fn(
      () =>
        new Promise((resolve) => {
          resolvePreview = () => resolve(jsonResponse({ url: "https://cdn.example/1.mp3" }));
        }),
    );
    const { result, unmount } = renderHook(() => usePreviewPlayer());

    act(() => result.current.toggle(TRACK));
    unmount();
    await act(async () => resolvePreview());

    expect(played).toEqual([]);
  });

  it("stop silences the playing preview", async () => {
    mockFetch({ "GET /previews": { status: 200, body: { url: "https://cdn.example/1.mp3" } } });
    const { result } = renderHook(() => usePreviewPlayer());
    act(() => result.current.toggle(TRACK));
    await waitFor(() => expect(result.current.playingId).toBe("1"));

    act(() => result.current.stop());

    expect(result.current.playingId).toBeNull();
  });

  it("carries on from where it was paused, without fetching again", async () => {
    mockFetch({ "GET /previews": { status: 200, body: { url: "https://cdn.example/1.mp3" } } });
    const { result } = renderHook(() => usePreviewPlayer());
    act(() => result.current.toggle(TRACK));
    await waitFor(() => expect(result.current.playingId).toBe("1"));
    act(() => result.current.toggle(TRACK));

    act(() => result.current.toggle(TRACK));

    expect(result.current.playingId).toBe("1");
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it("a preview that can't be played is marked unavailable", async () => {
    let audio;
    window.HTMLMediaElement.prototype.play.mockImplementation(function play() {
      audio = this;
      return Promise.resolve();
    });
    mockFetch({ "GET /previews": { status: 200, body: { url: "https://cdn.example/expired.mp3" } } });
    const { result } = renderHook(() => usePreviewPlayer());
    act(() => result.current.toggle(TRACK));
    await waitFor(() => expect(result.current.playingId).toBe("1"));

    act(() => void audio.dispatchEvent(new Event("error")));

    expect(result.current.playingId).toBeNull();
    expect(result.current.isUnavailable("1")).toBe(true);
  });
});
