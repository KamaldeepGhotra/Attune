import { useEffect, useRef } from "react";

import { getLoginUrl, sendFeedback } from "../api/client";
import useFeed from "../hooks/useFeed";
import { usePlayer } from "../player/PlayerContext";
import SongRow from "./SongRow";
import TrackMenu from "./TrackMenu";

const EXHAUSTED_COPY = "You've reached the end of new songs for these settings. Try Hidden gems or another playlist.";

function LoadingRows({ count = 6 }) {
  return (
    <div role="status" aria-live="polite">
      <p className="sr-only">Finding new songs for you…</p>
      <ul className="space-y-1" aria-hidden="true">
        {Array.from({ length: count }, (_, index) => (
          <li key={index} className="flex items-center gap-4 p-3 animate-pulse">
            <div className="h-16 w-16 rounded-md bg-white/10" />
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
export default function Feed({ params, addToId, onNeedPlaylist, playlistsApi, onSessionExpired, onFindVibe }) {
  const feed = useFeed(params, { onSessionExpired });
  const player = usePlayer();
  const sentinelRef = useRef(null);
  const { setQueue, stop } = player;
  const { loadMore } = feed;
  const paramsKey = JSON.stringify(params);

  useEffect(() => {
    setQueue(feed.tracks);
  }, [feed.tracks, setQueue]);

  // A new set of songs means the old preview no longer belongs on screen.
  useEffect(() => {
    stop();
  }, [paramsKey, stop]);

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
  }, [loadMore, feed.status, feed.tracks.length]);

  const addThenReplace = (track, playlistId) =>
    playlistsApi.add(track, playlistId).then((added) => {
      if (added) feed.replace(track.id);
    });

  const handleAdd = (track) => {
    if (addToId) {
      addThenReplace(track, addToId);
    } else {
      onNeedPlaylist();
    }
  };

  const handleReject = (track) => {
    sendFeedback(track, "rejected").catch(() => {});
    feed.replace(track.id);
  };

  return (
    <div>
      {playlistsApi.needsReconnect && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-4 py-3 text-sm text-yellow-200">
          <p>Reconnect Spotify to add songs</p>
          <a href={getLoginUrl()} className="rounded-full bg-[#1DB954] px-4 py-1.5 font-semibold text-black hover:bg-[#1ed760]">
            Reconnect
          </a>
        </div>
      )}

      {feed.notice && (
        <p className="mb-4 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-4 py-3 text-sm text-yellow-200">{feed.notice}</p>
      )}

      {feed.status === "loading" && <LoadingRows />}

      {feed.status === "error" && (
        <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 p-6 text-center">
          <p className="text-red-200">
            {feed.errorStatus === 503
              ? "Spotify is limiting requests right now. Try again in a few minutes."
              : "Couldn't load songs. Spotify or a music service may be busy."}
          </p>
          <button
            type="button"
            onClick={feed.retry}
            className="mt-4 rounded-full bg-white px-5 py-2 text-sm font-semibold text-black hover:bg-gray-200"
          >
            Try again
          </button>
        </div>
      )}

      {feed.status === "ready" && (
        <>
          <ul className="space-y-1">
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
                menu={
                  <TrackMenu
                    track={track}
                    playlists={playlistsApi.playlists}
                    excludeId={addToId}
                    isAdded={(playlistId) => playlistsApi.isAdded(track.id, playlistId)}
                    isPending={(playlistId) => playlistsApi.isPending(track.id, playlistId)}
                    onAdd={(playlistId) => addThenReplace(track, playlistId)}
                    onCreate={(name) =>
                      playlistsApi.create(name, track.id).then((playlist) => playlist && addThenReplace(track, playlist.id))
                    }
                  />
                }
              />
            ))}
          </ul>

          {feed.noSeeds ? (
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-8 text-center">
              <p className="text-gray-300">Spotify doesn't have enough of your listening history for us to start from yet.</p>
              {onFindVibe && (
                <button
                  type="button"
                  onClick={onFindVibe}
                  className="mt-4 rounded-full bg-[#1DB954] px-5 py-2 text-sm font-semibold text-black hover:bg-[#1ed760]"
                >
                  Try Find a vibe
                </button>
              )}
            </div>
          ) : feed.exhausted ? (
            <p className="py-10 text-center text-gray-400">{EXHAUSTED_COPY}</p>
          ) : (
            <div ref={sentinelRef} className="py-8 text-center text-sm text-gray-500">
              {feed.loadingMore ? "Finding more songs…" : ""}
            </div>
          )}
        </>
      )}
    </div>
  );
}
