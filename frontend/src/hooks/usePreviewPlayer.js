import { useCallback, useEffect, useRef, useState } from "react";

import { fetchPreview } from "../api/client";

// One shared audio element for the whole page, so only one preview plays at a time.
// onEnded runs when a preview plays to its end.
export default function usePreviewPlayer(onEnded) {
  const audioRef = useRef(null);
  const requestedIdRef = useRef(null);
  const loadedIdRef = useRef(null); // the song in the audio element, so a paused one can carry on
  const onEndedRef = useRef(onEnded);
  onEndedRef.current = onEnded;
  const [playingId, setPlayingId] = useState(null);
  const [loadingId, setLoadingId] = useState(null);
  const [progress, setProgress] = useState(0);
  const [unavailableIds, setUnavailableIds] = useState(() => new Set());

  const getAudio = () => {
    if (!audioRef.current) {
      const audio = new Audio();
      audio.addEventListener("timeupdate", () => {
        if (audio.duration) setProgress(audio.currentTime / audio.duration);
      });
      audio.addEventListener("ended", () => {
        requestedIdRef.current = null;
        loadedIdRef.current = null;
        setPlayingId(null);
        setProgress(0);
        onEndedRef.current?.();
      });
      // Preview links expire, and some files don't play.
      audio.addEventListener("error", () => {
        const failedId = loadedIdRef.current;
        if (!failedId) return;
        requestedIdRef.current = null;
        loadedIdRef.current = null;
        setPlayingId(null);
        setProgress(0);
        setUnavailableIds((ids) => new Set(ids).add(failedId));
      });
      audioRef.current = audio;
    }
    return audioRef.current;
  };

  const stop = useCallback(() => {
    requestedIdRef.current = null;
    loadedIdRef.current = null;
    audioRef.current?.pause();
    setPlayingId(null);
    setLoadingId(null);
    setProgress(0);
  }, []);

  useEffect(
    () => () => {
      // Forget any preview still loading, so it can't start playing after the page is gone.
      requestedIdRef.current = null;
      audioRef.current?.pause();
    },
    [],
  );

  const toggle = useCallback(
    (track) => {
      const audio = getAudio();
      const play = () => {
        setPlayingId(track.id);
        audio.play().catch(() => {
          if (requestedIdRef.current === track.id) setPlayingId(null);
        });
      };
      audio.pause();

      if (requestedIdRef.current === track.id && playingId === track.id) {
        requestedIdRef.current = null;
        setPlayingId(null);
        return;
      }

      requestedIdRef.current = track.id;
      if (loadedIdRef.current === track.id) {
        setLoadingId(null);
        play();
        return;
      }

      loadedIdRef.current = null;
      setProgress(0);
      setPlayingId(null);
      setLoadingId(track.id);

      fetchPreview(track)
        .then(({ url }) => {
          // The user may have clicked another song while this one was loading.
          if (requestedIdRef.current !== track.id) return;
          setLoadingId(null);
          if (!url) {
            requestedIdRef.current = null;
            setUnavailableIds((ids) => new Set(ids).add(track.id));
            return;
          }
          loadedIdRef.current = track.id;
          audio.src = url;
          play();
        })
        .catch(() => {
          if (requestedIdRef.current === track.id) setLoadingId(null);
        });
    },
    [playingId],
  );

  const isUnavailable = useCallback((trackId) => unavailableIds.has(trackId), [unavailableIds]);

  return { playingId, loadingId, progress, isUnavailable, toggle, stop };
}
