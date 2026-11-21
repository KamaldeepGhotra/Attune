import { useCallback, useEffect, useRef, useState } from "react";

import { fetchFeed } from "../api/client";

const PAGE_SIZE = 10;

// An endless list of songs for one set of feed settings. Changing the settings starts a fresh list.
export default function useFeed(params, { onSessionExpired } = {}) {
  const paramsKey = JSON.stringify(params);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState({ status: "loading", tracks: [], notice: null, exhausted: false, noSeeds: false });
  const [loadingMore, setLoadingMore] = useState(false);
  const generation = useRef(0);
  const loadingMoreRef = useRef(false);
  const replacing = useRef(new Set());
  const sessionExpiredRef = useRef(onSessionExpired);
  sessionExpiredRef.current = onSessionExpired;
  const tracksRef = useRef(state.tracks);
  tracksRef.current = state.tracks;

  const query = useCallback((limit) => fetchFeed({ ...JSON.parse(paramsKey), limit }), [paramsKey]);

  const handleError = useCallback((error, onOther) => {
    if (error.status === 401) {
      sessionExpiredRef.current?.();
    } else {
      onOther();
    }
  }, []);

  useEffect(() => {
    const current = ++generation.current;
    loadingMoreRef.current = false;
    replacing.current = new Set();
    setLoadingMore(false);
    setState({ status: "loading", tracks: [], notice: null, exhausted: false, noSeeds: false });
    query(PAGE_SIZE)
      .then((data) => {
        if (current !== generation.current) return;
        setState({
          status: "ready",
          tracks: data.tracks,
          notice: data.notice,
          exhausted: data.exhausted,
          noSeeds: Boolean(data.no_seeds),
        });
      })
      .catch((error) => {
        if (current !== generation.current) return;
        handleError(error, () => setState((previous) => ({ ...previous, status: "error", errorStatus: error.status })));
      });
  }, [query, attempt, handleError]);

  const loadMore = useCallback(() => {
    if (loadingMoreRef.current || state.status !== "ready" || state.exhausted) return;
    const current = generation.current;
    loadingMoreRef.current = true;
    setLoadingMore(true);
    query(PAGE_SIZE)
      .then((data) => {
        if (current !== generation.current) return;
        setState((previous) => {
          const known = new Set(previous.tracks.map((track) => track.id));
          const fresh = data.tracks.filter((track) => !known.has(track.id));
          return { ...previous, tracks: [...previous.tracks, ...fresh], exhausted: data.exhausted || fresh.length === 0 };
        });
      })
      .catch((error) => handleError(error, () => {}))
      .finally(() => {
        if (current !== generation.current) return;
        loadingMoreRef.current = false;
        setLoadingMore(false);
      });
  }, [query, state.status, state.exhausted, handleError]);

  // Remove a song (added or rejected) and put a fresh one in its place.
  const replace = useCallback(
    (trackId) => {
      if (replacing.current.has(trackId)) return;
      replacing.current.add(trackId);
      const current = generation.current;
      const position = tracksRef.current.findIndex((track) => track.id === trackId);
      setState((previous) => ({ ...previous, tracks: previous.tracks.filter((track) => track.id !== trackId) }));
      query(1)
        .then((data) => {
          if (current !== generation.current) return;
          setState((previous) => {
            const known = new Set(previous.tracks.map((track) => track.id));
            const fresh = data.tracks.filter((track) => !known.has(track.id));
            if (!fresh.length) return { ...previous, exhausted: previous.exhausted || data.exhausted };
            const tracks = [...previous.tracks];
            tracks.splice(position < 0 ? tracks.length : Math.min(position, tracks.length), 0, ...fresh);
            return { ...previous, tracks };
          });
        })
        .catch((error) => handleError(error, () => {}))
        .finally(() => replacing.current.delete(trackId));
    },
    [query, handleError],
  );

  const retry = useCallback(() => setAttempt((value) => value + 1), []);

  return { ...state, loadingMore, loadMore, replace, retry };
}
