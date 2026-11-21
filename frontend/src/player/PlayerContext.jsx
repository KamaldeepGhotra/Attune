import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";

import usePreviewPlayer from "../hooks/usePreviewPlayer";

const PlayerContext = createContext(null);

// One preview player for the whole app, so the player bar keeps working across tabs, with a queue for Next.
export function PlayerProvider({ children }) {
  const player = usePreviewPlayer();
  // Depend on the player's individual functions, not the player object (a new object every render),
  // so stop/toggle/next keep the same identity and effects that use them don't re-run on every render.
  const { toggle: togglePreview, stop: stopPreview, isUnavailable } = player;
  const [current, setCurrent] = useState(null);
  const queueRef = useRef([]);

  const setQueue = useCallback((tracks) => {
    queueRef.current = tracks;
  }, []);

  const toggle = useCallback(
    (track) => {
      setCurrent(track);
      togglePreview(track);
    },
    [togglePreview],
  );

  const stop = useCallback(() => {
    setCurrent(null);
    stopPreview();
  }, [stopPreview]);

  const next = useCallback(() => {
    const queue = queueRef.current;
    const index = queue.findIndex((track) => track.id === current?.id);
    const upcoming = queue.slice(index + 1).find((track) => !isUnavailable(track.id));
    if (upcoming) {
      toggle(upcoming);
    } else {
      stop();
    }
  }, [current, isUnavailable, stop, toggle]);

  const value = useMemo(
    () => ({ ...player, toggle, stop, next, current, setQueue }),
    [player, toggle, stop, next, current, setQueue],
  );
  return <PlayerContext.Provider value={value}>{children}</PlayerContext.Provider>;
}

export function usePlayer() {
  return useContext(PlayerContext);
}
