import { useCallback, useEffect, useRef, useState } from "react";

import { addToPlaylist, createPlaylist, fetchPlaylists, sendFeedback } from "../api/client";

const ADD_TO_STORAGE_KEY = "attune.addToPlaylist";

function readStoredAddTo() {
  try {
    return localStorage.getItem(ADD_TO_STORAGE_KEY);
  } catch {
    return null;
  }
}

function storeAddTo(playlistId) {
  try {
    localStorage.setItem(ADD_TO_STORAGE_KEY, playlistId);
  } catch {
    // Remembering the choice is a convenience; the app works without it.
  }
}

const keyOf = (trackId, playlistId) => `${trackId}:${playlistId}`;

const ADD_ERRORS = {
  404: "Couldn't find this song on Spotify.",
  503: "Spotify is busy right now. Try again in a few minutes.",
};
const DEFAULT_ADD_ERROR = "Couldn't add this song. Try again.";

// Guests can't change a Spotify account, so their Add is a Like: it steers the suggestions and is kept under this name.
export const LIKES = "likes";

// The user's playlists, the remembered "Add to" playlist, and adding songs / creating playlists.
export default function usePlaylists(onSessionExpired, guest = false) {
  const [playlists, setPlaylists] = useState(null);
  const [playlistsFailed, setPlaylistsFailed] = useState(false);
  const [addToId, setAddToId] = useState("");
  const [added, setAdded] = useState(() => new Set());
  const [pending, setPending] = useState(() => new Set());
  const [addErrors, setAddErrors] = useState(() => new Map());
  const [createFailed, setCreateFailed] = useState(false);
  const [needsReconnect, setNeedsReconnect] = useState(false);
  // A ref, not state, so a quick double-click can't send the same song twice before React re-renders.
  const pendingRef = useRef(new Set());

  const loadPlaylists = useCallback(() => {
    setPlaylistsFailed(false);
    fetchPlaylists()
      .then((list) => {
        setPlaylists(list);
        const stored = readStoredAddTo();
        if (stored && list.some((playlist) => playlist.id === stored)) setAddToId(stored);
      })
      .catch(() => setPlaylistsFailed(true));
  }, []);

  useEffect(loadPlaylists, [loadPlaylists]);

  const chooseAddTo = useCallback((playlistId) => {
    setAddToId(playlistId);
    storeAddTo(playlistId);
  }, []);

  const handleWriteError = useCallback(
    (error, trackId) => {
      if (error.status === 403) {
        setNeedsReconnect(true);
      } else if (error.status === 401) {
        onSessionExpired();
      } else if (trackId) {
        setAddErrors((errors) => new Map(errors).set(trackId, ADD_ERRORS[error.status] ?? DEFAULT_ADD_ERROR));
      } else {
        setCreateFailed(true);
      }
    },
    [onSessionExpired],
  );

  const add = useCallback(
    (track, playlistId) => {
      const key = keyOf(track.id, playlistId);
      if (pendingRef.current.has(key)) return Promise.resolve(false);
      pendingRef.current.add(key);
      setPending(new Set(pendingRef.current));
      setAddErrors((errors) => {
        const next = new Map(errors);
        next.delete(track.id);
        return next;
      });
      return (guest ? sendFeedback(track, "added") : addToPlaylist(playlistId, track))
        .then(() => {
          setAdded((keys) => new Set(keys).add(key));
          return true;
        })
        .catch((error) => {
          handleWriteError(error, track.id);
          return false;
        })
        .finally(() => {
          pendingRef.current.delete(key);
          setPending(new Set(pendingRef.current));
        });
    },
    [handleWriteError, guest],
  );

  const create = useCallback(
    (name, trackId) => {
      setCreateFailed(false);
      return createPlaylist(name)
        .then((playlist) => {
          setPlaylists((list) => [...(list ?? []), playlist]);
          return playlist;
        })
        .catch((error) => {
          handleWriteError(error, trackId);
          return null;
        });
    },
    [handleWriteError],
  );

  const isAdded = useCallback((trackId, playlistId) => added.has(keyOf(trackId, playlistId)), [added]);
  const isPending = useCallback((trackId, playlistId) => pending.has(keyOf(trackId, playlistId)), [pending]);
  const addError = useCallback((trackId) => addErrors.get(trackId) ?? null, [addErrors]);

  return { guest, playlists, playlistsFailed, loadPlaylists, addToId, chooseAddTo, add, create, isAdded, isPending, addError, createFailed, needsReconnect };
}
