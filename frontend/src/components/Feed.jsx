import { useEffect, useRef, useState } from "react";

import { getLoginUrl } from "../api/client";
import useFeed from "../hooks/useFeed";
import { LIKES } from "../hooks/usePlaylists";
import useSeen from "../hooks/useSeen";
import useUndoableReject from "../hooks/useUndoableReject";
import { usePlayer } from "../player/PlayerContext";
import Message, { PRIMARY_BUTTON } from "./Message";
import SongRow from "./SongRow";
import TrackMenu, { spotifyLink } from "./TrackMenu";

const TOAST_MS = 3000;
const LIKE_LABELS = ["Like", "Like", "Liked"];
const EXHAUSTED_COPY = "You've reached the end of new songs for these settings. Try another Show or Discovery setting.";

const TOAST_CLASS = "pointer-events-auto max-w-full truncate rounded-full border border-white/10 bg-raised px-5 py-2.5 shadow-2xl";

function errorCopy(status) {
  return status === 503
    ? "Spotify is limiting requests right now. Try again in a few minutes."
    : "Couldn't load songs. Spotify or a music service may be busy.";
}

function LoadingRows({ count = 6 }) {
  return (
    <div role="status" aria-live="polite">
      <p className="sr-only">Finding new songs for you…</p>
      <ul className="space-y-1" aria-hidden="true">
        {Array.from({ length: count }, (_, index) => (
          <li key={index} className="flex items-center gap-4 p-3 animate-pulse">
            <div className="h-16 w-16 rounded-lg bg-white/10 sm:h-[4.5rem] sm:w-[4.5rem]" />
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

// An endless list of new songs. Adding or rejecting a song swaps in a fresh one; scrolling loads more.
export default function Feed({ params, addToId: chosenId, playlistsApi, onSessionExpired, onFindVibe }) {
  const { guest } = playlistsApi;
  const addToId = guest ? LIKES : chosenId;
  const feed = useFeed(params, { onSessionExpired });
  const player = usePlayer();
  const sentinelRef = useRef(null);
  const listRef = useRef(null);
  const { rejected, reject, commit: commitReject, clear: clearReject } = useUndoableReject();
  const [askingFor, setAskingFor] = useState(null); // the song waiting for a playlist to be chosen
  const [addedTo, setAddedTo] = useState(null);
  const { setQueue, stop } = player;
  const { loadMore } = feed;
  const paramsKey = JSON.stringify(params);

  useEffect(() => {
    setQueue(feed.tracks);
  }, [feed.tracks, setQueue]);

  // A new set of songs means the old preview no longer belongs on screen.
  useEffect(() => {
    stop();
    commitReject();
  }, [paramsKey, stop, commitReject]);

  useSeen(listRef, feed.tracks);

  useEffect(() => {
    const sentinel = sentinelRef.current;
    if (!sentinel || typeof IntersectionObserver === "undefined") return undefined;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) loadMore();
    });
    observer.observe(sentinel);
    return () => observer.disconnect();
    // Re-observe whenever the list changes: if the end of the list is still on screen after more songs
    // arrive (or after rows are replaced), a fresh observer fires again instead of loading silently stopping.
  }, [loadMore, feed.status, feed.tracks.length, feed.loadMoreError]);

  useEffect(() => {
    if (!addedTo) return undefined;
    const timer = setTimeout(() => setAddedTo(null), TOAST_MS);
    return () => clearTimeout(timer);
  }, [addedTo]);

  const addThenReplace = (track, playlistId, playlistName) =>
    playlistsApi.add(track, playlistId).then((added) => {
      if (!added) return;
      // An object, so adding twice to the same playlist restarts the message's timer.
      setAddedTo({ name: playlistName ?? playlistsApi.playlists?.find((playlist) => playlist.id === playlistId)?.name ?? "your playlist" });
      feed.replace(track.id);
    });

  // A playlist picked because Add had nowhere to go becomes the one Add uses from then on.
  const addFromMenu = (track, playlistId, playlistName) => {
    if (askingFor === track.id) playlistsApi.chooseAddTo(playlistId);
    addThenReplace(track, playlistId, playlistName);
  };

  const handleAdd = (track) => {
    if (guest) {
      playlistsApi.add(track, LIKES); // stays in the list, so it can still be opened in Spotify
    } else if (addToId) {
      addThenReplace(track, addToId);
    } else {
      setAskingFor(track.id);
    }
  };

  const handleReject = (track) => {
    if (player.current?.id === track.id) player.next();
    reject(track, feed.tracks.indexOf(track));
    feed.replace(track.id);
  };

  const handleUndo = () => {
    feed.restore(rejected.track, rejected.position);
    clearReject();
  };

  return (
    <div>
      {playlistsApi.needsReconnect && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-4 py-3 text-sm text-yellow-200">
          <p>Reconnect Spotify to add songs</p>
          <a href={getLoginUrl()} className={PRIMARY_BUTTON}>
            Reconnect
          </a>
        </div>
      )}

      {feed.notice && (
        <p className="mb-4 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-4 py-3 text-sm text-yellow-200">{feed.notice}</p>
      )}

      {feed.status === "loading" && <LoadingRows />}

      {feed.status === "error" && (
        <Message alert title={errorCopy(feed.errorStatus)} action="Try again" onAction={feed.retry} />
      )}

      {feed.status === "ready" && (
        <>
          <ul ref={listRef} className="space-y-1">
            {feed.tracks.map((track) => (
              <SongRow
                key={track.id}
                track={track}
                preview={{
                  playing: player.playingId === track.id,
                  loading: player.loadingId === track.id,
                  unavailable: player.isUnavailable(track.id),
                  progress: player.progress,
                }}
                onTogglePreview={() => player.toggle(track)}
                added={Boolean(addToId) && playlistsApi.isAdded(track.id, addToId)}
                adding={Boolean(addToId) && playlistsApi.isPending(track.id, addToId)}
                addError={playlistsApi.addError(track.id)}
                onAdd={() => handleAdd(track)}
                onReject={() => handleReject(track)}
                addLabels={guest ? LIKE_LABELS : undefined}
                menu={guest ? (
                  <a
                    href={spotifyLink(track)}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={`Open ${track.name} in Spotify`}
                    className="whitespace-nowrap rounded-full px-3 py-1.5 text-sm font-medium text-gray-300 transition-colors hover:bg-white/10 hover:text-white"
                  >
                    Open in Spotify
                  </a>
                ) : (
                  <TrackMenu
                    track={track}
                    playlists={playlistsApi.playlists}
                    excludeId={addToId}
                    isAdded={(playlistId) => playlistsApi.isAdded(track.id, playlistId)}
                    isPending={(playlistId) => playlistsApi.isPending(track.id, playlistId)}
                    asking={askingFor === track.id}
                    onAskingDone={() => setAskingFor(null)}
                    onAdd={(playlistId) => addFromMenu(track, playlistId)}
                    onCreate={(name) =>
                      playlistsApi.create(name, track.id).then((playlist) => playlist && addFromMenu(track, playlist.id, playlist.name))
                    }
                  />
                )}
              />
            ))}
          </ul>

          {feed.noSeeds ? (
            <Message
              title={
                guest ? "We couldn't find anything to start from in your playlists." : "Spotify doesn't have enough of your listening history for us to start from yet."
              }
              action={onFindVibe && "Try Find a vibe"}
              onAction={onFindVibe}
              primary
            />
          ) : feed.exhausted ? (
            <p className="py-10 text-center text-gray-400">{EXHAUSTED_COPY}</p>
          ) : feed.loadMoreError ? (
            <div className="mt-4">
              <Message alert title={errorCopy(feed.loadMoreError.status)} action="Try again" onAction={loadMore} />
            </div>
          ) : (
            <div ref={sentinelRef} className="py-8 text-center text-sm text-gray-500">
              {feed.loadingMore ? "Finding more songs…" : ""}
            </div>
          )}
        </>
      )}

      <div role="status" className="pointer-events-none fixed inset-x-4 bottom-24 z-20 flex flex-col items-center gap-2 text-sm">
        {addedTo && <p className={TOAST_CLASS}>Added to {addedTo.name}</p>}
        {rejected && (
          <div className={`${TOAST_CLASS} flex items-center gap-4`}>
            <span className="truncate">Removed {rejected.track.name}</span>
            <button type="button" onClick={handleUndo} className="font-semibold text-accent hover:text-accent-bright">
              Undo
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
