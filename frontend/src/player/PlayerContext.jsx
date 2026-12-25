import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";

import usePreviewPlayer from "../hooks/usePreviewPlayer";

const PlayerContext = createContext(null);

// One preview player for the whole app, so the player bar keeps working across tabs, with a queue for Next.
export function PlayerProvider({ children }) {
  const nextRef = useRef(null);
  const player = usePreviewPlayer(useCallback(() => nextRef.current(), []));
  // Depend on the player's individual functions, not the player object (a new object every render),
  // so stop/toggle/next keep the same identity and effects that use them don't re-run on every render.
  const { toggle: togglePreview, stop: stopPreview, isUnavailable } = player;
  const [current, setCurrent] = useState(null);
  const queueRef = useRef([]);
  const positionRef = useRef(-1); // where the current song is (or was, once added or rejected) in the queue
  const currentIdRef = useRef(null);

  const setQueue = useCallback((tracks) => {
    queueRef.current = tracks;
    const index = tracks.findIndex((track) => track.id === currentIdRef.current);
    if (index >= 0) positionRef.current = index;
  }, []);

  const toggle = useCallback(
    (track) => {
      setCurrent(track);
      currentIdRef.current = track.id;
      positionRef.current = queueRef.current.findIndex((item) => item.id === track.id);
      togglePreview(track);
    },
    [togglePreview],
  );

  const stop = useCallback(() => {
    setCurrent(null);
    currentIdRef.current = null;
    positionRef.current = -1;
    stopPreview();
  }, [stopPreview]);

  const next = useCallback(() => {
    const queue = queueRef.current;
    const stillThere = queue[positionRef.current]?.id === currentIdRef.current;
    // If the song was replaced, whatever took its place is next.
    const from = stillThere ? positionRef.current + 1 : Math.max(positionRef.current, 0);
    const upcoming = queue.slice(from).find((track) => !isUnavailable(track.id));
    if (upcoming) {
      toggle(upcoming);
    } else {
      stop();
    }
  }, [isUnavailable, stop, toggle]);
  nextRef.current = next;

  const value = useMemo(
    () => ({ ...player, toggle, stop, next, current, setQueue }),
    [player, toggle, stop, next, current, setQueue],
  );
  return <PlayerContext.Provider value={value}>{children}</PlayerContext.Provider>;
}

export function usePlayer() {
  return useContext(PlayerContext);
}
