import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import useFeed, { FeedCacheContext } from "../useFeed";

const track = (id) => ({ id, name: `Song ${id}`, artists: [{ name: "X" }] });

function feedServer(pages) {
  const calls = [];
  global.fetch = vi.fn((url) => {
    const params = Object.fromEntries(new URL(url).searchParams);
    calls.push(params);
    const body = pages.shift() ?? { tracks: [], notice: null, exhausted: true };
    return Promise.resolve({ ok: true, status: 200, json: async () => body });
  });
  return calls;
}

const page = (...ids) => ({ tracks: ids.map(track), notice: null, exhausted: false });

describe("useFeed", () => {
  it("loads the first page", async () => {
    const calls = feedServer([page("1", "2")]);

    const { result } = renderHook(() => useFeed({ tab: "for_you", discovery: "mix" }));

    await waitFor(() => expect(result.current.status).toBe("ready"));
    expect(result.current.tracks.map((t) => t.id)).toEqual(["1", "2"]);
    expect(calls[0]).toEqual({ tab: "for_you", discovery: "mix", limit: "10", restart: "true" });
  });

  it("refetches from scratch when params change", async () => {
    const calls = feedServer([page("1"), page("9")]);
    const { result, rerender } = renderHook(({ params }) => useFeed(params), {
      initialProps: { params: { tab: "for_you", discovery: "mix" } },
    });
    await waitFor(() => expect(result.current.tracks).toHaveLength(1));

    rerender({ params: { tab: "for_you", discovery: "hidden" } });

    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["9"]));
    expect(calls[1].discovery).toBe("hidden");
  });

  it("loadMore appends without duplicates", async () => {
    feedServer([page("1", "2"), page("2", "3")]);
    const { result } = renderHook(() => useFeed({ tab: "for_you" }));
    await waitFor(() => expect(result.current.status).toBe("ready"));

    act(() => {
      result.current.loadMore();
      result.current.loadMore();
    });

    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["1", "2", "3"]));
    expect(global.fetch).toHaveBeenCalledTimes(2);
  });

  it("replace swaps one row for a new track in the same place", async () => {
    const calls = feedServer([page("1", "2", "3"), page("4")]);
    const { result } = renderHook(() => useFeed({ tab: "for_you" }));
    await waitFor(() => expect(result.current.status).toBe("ready"));

    act(() => result.current.replace("2"));

    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["1", "4", "3"]));
    expect(calls[1].limit).toBe("1");
  });

  it("replace ignores a second call for the same row", async () => {
    feedServer([page("1", "2"), page("3"), page("4")]);
    const { result } = renderHook(() => useFeed({ tab: "for_you" }));
    await waitFor(() => expect(result.current.status).toBe("ready"));

    act(() => {
      result.current.replace("2");
      result.current.replace("2");
    });

    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["1", "3"]));
    expect(global.fetch).toHaveBeenCalledTimes(2);
  });

  it("reports an expired session", async () => {
    global.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 401, json: async () => ({}) }));
    const onSessionExpired = vi.fn();

    renderHook(() => useFeed({ tab: "for_you" }, { onSessionExpired }));

    await waitFor(() => expect(onSessionExpired).toHaveBeenCalledOnce());
  });

  it("keeps its songs when it is closed and opened again", async () => {
    feedServer([page("1", "2"), page("9")]);
    const cache = new Map();
    const wrapper = ({ children }) => <FeedCacheContext.Provider value={cache}>{children}</FeedCacheContext.Provider>;
    const first = renderHook(() => useFeed({ tab: "for_you" }), { wrapper });
    await waitFor(() => expect(first.result.current.status).toBe("ready"));
    first.unmount();

    const second = renderHook(() => useFeed({ tab: "for_you" }), { wrapper });

    expect(second.result.current.tracks.map((t) => t.id)).toEqual(["1", "2"]);
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it("keeps each setting's songs apart when switching back and forth", async () => {
    feedServer([page("1"), page("9")]);
    const cache = new Map();
    const wrapper = ({ children }) => <FeedCacheContext.Provider value={cache}>{children}</FeedCacheContext.Provider>;
    const { result, rerender } = renderHook(({ discovery }) => useFeed({ tab: "for_you", discovery }), {
      wrapper,
      initialProps: { discovery: "mix" },
    });
    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["1"]));
    rerender({ discovery: "hidden" });
    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["9"]));

    rerender({ discovery: "mix" });

    await waitFor(() => expect(result.current.tracks.map((t) => t.id)).toEqual(["1"]));
    expect(global.fetch).toHaveBeenCalledTimes(2);
  });
});
