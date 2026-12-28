import { useState } from "react";

import Feed from "../components/Feed";
import { MusicIcon } from "../components/Icons";
import Message from "../components/Message";
import PageHeader from "../components/PageHeader";
import useStoredState from "../hooks/useStoredState";

const FILTER_FROM = 9; // fewer playlists than this fit on screen, so there's nothing to search

const songCount = (count) => `${count} ${count === 1 ? "song" : "songs"}`;

function Cover({ playlist, className }) {
  return playlist.image_url ? (
    <img src={playlist.image_url} alt="" loading="lazy" className={`object-cover ${className}`} />
  ) : (
    <span className={`flex items-center justify-center bg-white/10 text-gray-500 ${className}`}>
      <MusicIcon className="h-8 w-8" />
    </span>
  );
}

function PlaylistGrid({ playlists, onChoose }) {
  const [filter, setFilter] = useState("");
  const shown = playlists.filter((playlist) => playlist.name.toLowerCase().includes(filter.trim().toLowerCase()));

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Pick a playlist to grow</h2>
        {playlists.length >= FILTER_FROM && (
          <input
            type="search"
            aria-label="Search your playlists"
            placeholder="Search your playlists"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            className="w-full rounded-full bg-white/[0.07] px-4 py-2 text-sm placeholder:text-gray-500 sm:w-64"
          />
        )}
      </div>
      {shown.length === 0 && <p className="py-10 text-center text-gray-400">No playlists match "{filter.trim()}"</p>}
      <ul className="-mx-3 grid grid-cols-2 gap-1 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {shown.map((playlist) => (
          <li key={playlist.id}>
            <button type="button" onClick={() => onChoose(playlist.id)} className="w-full rounded-xl p-3 text-left transition-colors hover:bg-white/5">
              <Cover playlist={playlist} className="aspect-square w-full rounded-lg" />
              <span className="mt-2 block truncate font-semibold">{playlist.name}</span>
              <span className="block text-sm text-gray-400">{songCount(playlist.track_count)}</span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

export default function GrowPlaylist({ switches, feedSettings, playlistsApi, onSessionExpired }) {
  const [storedId, setPlaylistId] = useStoredState("attune.growPlaylist", "");
  const { playlists, playlistsFailed, loadPlaylists } = playlistsApi;
  // Only grow a playlist that still exists.
  const playlist = playlists?.find((item) => item.id === storedId);

  if (playlist) {
    return (
      <section>
        <div className="mb-6 flex items-center gap-5">
          <Cover playlist={playlist} className="h-24 w-24 flex-shrink-0 rounded-xl sm:h-28 sm:w-28" />
          <div className="min-w-0">
            <p className="text-sm text-gray-400">Growing</p>
            <h1 className="truncate text-3xl font-bold tracking-tight sm:text-4xl">{playlist.name}</h1>
            <button type="button" onClick={() => setPlaylistId("")} className="mt-2 text-sm font-medium text-gray-300 underline-offset-4 hover:text-white hover:underline">
              Change playlist
            </button>
          </div>
        </div>
        <div className="mb-6">{switches}</div>
        <Feed
          params={{ tab: "playlist", playlist_id: playlist.id, ...feedSettings }}
          addToId={playlist.id}
          playlistsApi={playlistsApi}
          onSessionExpired={onSessionExpired}
        />
      </section>
    );
  }

  return (
    <section>
      <PageHeader title="Grow a playlist">Songs that belong in one of your playlists.{!playlistsApi.guest && " Add puts them straight in."}</PageHeader>
      {playlistsFailed ? (
        <Message alert title="Couldn't load your playlists. Spotify may be busy." action="Try again" onAction={loadPlaylists} />
      ) : playlists === null ? (
        <p role="status" className="py-10 text-center text-gray-400">
          Loading your playlists…
        </p>
      ) : playlists.length === 0 ? (
        <Message title="You don't have any playlists yet">Make one from the Add to menu in For You, then come back to grow it.</Message>
      ) : (
        <PlaylistGrid playlists={playlists} onChoose={setPlaylistId} />
      )}
    </section>
  );
}
