import { useEffect, useRef, useState } from "react";

import { addToPlaylist, createPlaylist, fetchPlaylists, fetchRecommendations, getLoginUrl } from "../api/client";
import AddToPicker from "../components/AddToPicker";
import TastePanel from "../components/TastePanel";
import TrackMenu from "../components/TrackMenu";
import TrackRow from "../components/TrackRow";
import usePreviewPlayer from "../hooks/usePreviewPlayer";

function LoadingRows() {
  return (
    <div role="status" aria-live="polite">
      <p className="sr-only">Finding new songs for you…</p>
      <ul className="space-y-1" aria-hidden="true">
        {Array.from({ length: 6 }, (_, index) => (
          <li key={index} className="flex items-center gap-4 p-3 animate-pulse">
            <div className="w-14 h-14 rounded bg-white/10" />
            <div className="flex-1 space-y-2">
              <div className="h-4 w-1/3 rounded bg-white/10" />
              <div className="h-3 w-1/4 rounded bg-white/10" />
              <div className="h-3 w-1/2 rounded bg-white/5" />
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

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
    // Remembering the choice is a convenience; the page works without it.
  }
}

function Subtitle({ data }) {
  if (data.source === "fallback") {
    return (
      <p className="rounded-lg border border-yellow-500/30 bg-yellow-500/10 px-4 py-3 text-sm text-yellow-200">
        Couldn't find new songs right now, so this is showing songs you already know instead. Try again in a moment.
      </p>
    );
  }
  const count = data.tracks.length;
  return (
    <p className="text-gray-400">
      {count} new {count === 1 ? "song" : "songs"} from artists you don't listen to yet
    </p>
  );
}

export default function Dashboard({ refreshKey, onSessionExpired }) {
  const [state, setState] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState({ based_on: "recent" });
  const player = usePreviewPlayer();
  const stopPreview = player.stop;
  const [playlists, setPlaylists] = useState(null);
  const [addToId, setAddToId] = useState("");
  const [added, setAdded] = useState(() => new Set());
  const [failedAdds, setFailedAdds] = useState(() => new Set());
  const [pendingAdds, setPendingAdds] = useState(() => new Set());
  const [createFailed, setCreateFailed] = useState(false);
  const [needsReconnect, setNeedsReconnect] = useState(false);
  const pendingAddsRef = useRef(new Set());
  const addToRef = useRef(null);

  useEffect(() => {
    fetchPlaylists()
      .then((list) => {
        setPlaylists(list);
        const stored = readStoredAddTo();
        if (stored && list.some((playlist) => playlist.id === stored)) setAddToId(stored);
      })
      .catch(() => setPlaylists([]));
  }, []);

  const chooseAddTo = (playlistId) => {
    setAddToId(playlistId);
    storeAddTo(playlistId);
  };

  const handleWriteError = (error, trackId) => {
    if (error.status === 403) {
      setNeedsReconnect(true);
    } else if (error.status === 401) {
      onSessionExpired();
    } else if (trackId) {
      setFailedAdds((ids) => new Set(ids).add(trackId));
    } else {
      setCreateFailed(true);
    }
  };

  const add = (track, playlistId) => {
    const key = `${track.id}:${playlistId}`;
    // A ref, not state, so a quick double-click can't send the same song twice before React re-renders.
    if (pendingAddsRef.current.has(key)) return;
    pendingAddsRef.current.add(key);
    setPendingAdds(new Set(pendingAddsRef.current));
    setFailedAdds((ids) => {
      const next = new Set(ids);
      next.delete(track.id);
      return next;
    });
    addToPlaylist(playlistId, track.uri)
      .then(() => setAdded((keys) => new Set(keys).add(key)))
      .catch((error) => handleWriteError(error, track.id))
      .finally(() => {
        pendingAddsRef.current.delete(key);
        setPendingAdds(new Set(pendingAddsRef.current));
      });
  };

  const create = (name, trackId) => {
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
  };

  const addWithPicker = (track) => {
    if (addToId) {
      add(track, addToId);
    } else {
      addToRef.current?.focus();
    }
  };

  useEffect(() => {
    let cancelled = false;
    stopPreview();
    setState({ status: "loading" });

    fetchRecommendations(query)
      .then((data) => {
        if (!cancelled) setState({ status: "loaded", data });
      })
      .catch((error) => {
        if (cancelled) return;
        if (error.status === 401) {
          onSessionExpired();
        } else {
          setState({ status: "error" });
        }
      });

    return () => {
      cancelled = true;
    };
  }, [query, refreshKey, attempt, onSessionExpired, stopPreview]);

  return (
    <main className="max-w-3xl mx-auto px-6 py-10">
      <h1 className="mb-6 text-4xl font-bold tracking-tight">Discover</h1>

      <TastePanel onSubmit={setQuery} disabled={state.status === "loading"} playlists={playlists} />

      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        {state.status === "loaded" && <Subtitle data={state.data} />}
        {state.status === "loaded" && state.data.tracks.length > 0 && (
          <AddToPicker
            playlists={playlists}
            value={addToId}
            onChange={chooseAddTo}
            onCreate={(name) => create(name).then((playlist) => playlist && chooseAddTo(playlist.id))}
            selectRef={addToRef}
          />
        )}
        {createFailed && <p className="w-full text-right text-sm text-red-300">Couldn't create the playlist. Try again.</p>}
        {state.status === "loading" && <p className="text-gray-400">Finding songs you'll like — this takes a few seconds.</p>}
      </div>

      {needsReconnect && (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-yellow-500/30 bg-yellow-500/10 px-4 py-3 text-sm text-yellow-200">
          <p>Reconnect Spotify to add songs</p>
          <a
            href={getLoginUrl()}
            className="rounded-full bg-[#1DB954] px-4 py-1.5 font-semibold text-black hover:bg-[#1ed760] transition-colors"
          >
            Reconnect
          </a>
        </div>
      )}

      {state.status === "loading" && <LoadingRows />}

      {state.status === "error" && (
        <div role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 p-6 text-center">
          <p className="text-red-200">Couldn't load recommendations. Spotify or the AI service may be busy.</p>
          <button
            type="button"
            onClick={() => setAttempt((value) => value + 1)}
            className="mt-4 rounded-full bg-white px-5 py-2 text-sm font-semibold text-black hover:bg-gray-200 transition-colors"
          >
            Try again
          </button>
        </div>
      )}

      {state.status === "loaded" &&
        (state.data.tracks.length === 0 ? (
          <p className="text-gray-400">No songs to show yet.</p>
        ) : (
          <ul className="space-y-1">
            {state.data.tracks.map((track) => (
              <TrackRow
                key={track.id}
                track={track}
                preview={{
                  playing: player.playingId === track.id,
                  loading: player.loadingId === track.id,
                  unavailable: player.isUnavailable(track.id),
                  progress: player.progress,
                }}
                onTogglePreview={() => player.toggle(track)}
                added={Boolean(addToId) && added.has(`${track.id}:${addToId}`)}
                adding={Boolean(addToId) && pendingAdds.has(`${track.id}:${addToId}`)}
                addFailed={failedAdds.has(track.id)}
                onAdd={() => addWithPicker(track)}
                menu={
                  <TrackMenu
                    track={track}
                    playlists={playlists}
                    excludeId={addToId}
                    isAdded={(playlistId) => added.has(`${track.id}:${playlistId}`)}
                    isPending={(playlistId) => pendingAdds.has(`${track.id}:${playlistId}`)}
                    onAdd={(playlistId) => add(track, playlistId)}
                    onCreate={(name) =>
                      create(name, track.id).then((playlist) => playlist && add(track, playlist.id))
                    }
                  />
                }
              />
            ))}
          </ul>
        ))}
    </main>
  );
}
