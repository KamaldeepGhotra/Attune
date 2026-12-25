import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { mockFetch } from "../../testUtils/mockFetch";
import { PlayerProvider, usePlayer } from "../PlayerContext";

const A = { id: "A", name: "Song A", artists: [{ name: "X" }] };
const B = { id: "B", name: "Song B", artists: [{ name: "Y" }] };

function renderPlayer() {
  return renderHook(() => usePlayer(), { wrapper: PlayerProvider });
}

describe("PlayerContext", () => {
  beforeEach(() => {
    vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(window.HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    mockFetch({ "GET /previews": { status: 200, body: { url: "https://cdn.example/clip.mp3" } } });
  });

  it("remembers the current track once it is played", async () => {
    const { result } = renderPlayer();

    act(() => result.current.toggle(A));

    await waitFor(() => expect(result.current.playingId).toBe("A"));
    expect(result.current.current).toEqual(A);
  });

  it("next plays the following track in the queue", async () => {
    const { result } = renderPlayer();
    act(() => result.current.setQueue([A, B]));
    act(() => result.current.toggle(A));
    await waitFor(() => expect(result.current.playingId).toBe("A"));

    act(() => result.current.next());

    await waitFor(() => expect(result.current.playingId).toBe("B"));
    expect(result.current.current).toEqual(B);
  });

  it("next at the end of the queue stops", async () => {
    const { result } = renderPlayer();
    act(() => result.current.setQueue([A]));
    act(() => result.current.toggle(A));
    await waitFor(() => expect(result.current.playingId).toBe("A"));

    act(() => result.current.next());

    expect(result.current.playingId).toBeNull();
  });

  it("stop clears the current track", async () => {
    const { result } = renderPlayer();
    act(() => result.current.toggle(A));
    await waitFor(() => expect(result.current.playingId).toBe("A"));

    act(() => result.current.stop());

    expect(result.current.current).toBeNull();
  });

  it("next carries on from the same place after the playing song is replaced", async () => {
    const C = { id: "C", name: "Song C", artists: [{ name: "Z" }] };
    const NEW = { id: "NEW", name: "New song", artists: [{ name: "Z" }] };
    const { result } = renderPlayer();
    act(() => result.current.setQueue([A, B, C]));
    act(() => result.current.toggle(B));
    await waitFor(() => expect(result.current.playingId).toBe("B"));
    act(() => result.current.setQueue([A, C]));
    act(() => result.current.setQueue([A, NEW, C]));

    act(() => result.current.next());

    await waitFor(() => expect(result.current.playingId).toBe("NEW"));
  });

  it("plays the next song when a preview ends", async () => {
    let audio;
    window.HTMLMediaElement.prototype.play.mockImplementation(function play() {
      audio = this;
      return Promise.resolve();
    });
    const { result } = renderPlayer();
    act(() => result.current.setQueue([A, B]));
    act(() => result.current.toggle(A));
    await waitFor(() => expect(result.current.playingId).toBe("A"));

    act(() => void audio.dispatchEvent(new Event("ended")));

    await waitFor(() => expect(result.current.playingId).toBe("B"));
  });
});
