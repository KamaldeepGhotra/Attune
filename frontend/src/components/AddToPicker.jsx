import { useState } from "react";

import NewPlaylistForm from "./NewPlaylistForm";

const NEW_PLAYLIST = "__new__";

// Where Add puts songs. Remembered, so it's chosen once.
export default function AddToPicker({ playlistsApi }) {
  if (playlistsApi.guest) return null; // guests have no Spotify account to add to
  return <Picker playlistsApi={playlistsApi} />;
}

function Picker({ playlistsApi }) {
  const { playlists, playlistsFailed, addToId, chooseAddTo, create, createFailed } = playlistsApi;
  const [creating, setCreating] = useState(false);

  if (creating) {
    return (
      <NewPlaylistForm
        onCreate={(name) => {
          setCreating(false);
          create(name).then((playlist) => playlist && chooseAddTo(playlist.id));
        }}
        onCancel={() => setCreating(false)}
      />
    );
  }

  const placeholder = playlistsFailed ? "Couldn't load playlists" : playlists === null ? "Loading playlists…" : "Choose a playlist…";
  return (
    <div className="w-full text-sm sm:w-auto">
      <div className="flex items-center gap-3">
        <span className="flex-shrink-0 text-gray-400" aria-hidden="true">
          Add to
        </span>
        <select
          aria-label="Add to"
          value={addToId}
          onChange={(event) => (event.target.value === NEW_PLAYLIST ? setCreating(true) : chooseAddTo(event.target.value))}
          className="min-w-0 flex-1 truncate sm:w-48 sm:flex-none rounded-full border-r-8 border-transparent bg-white/[0.07] px-3 py-2 font-medium text-white hover:bg-white/10"
        >
          <option value="">{placeholder}</option>
          {playlists?.map((playlist) => (
            <option key={playlist.id} value={playlist.id}>
              {playlist.name}
            </option>
          ))}
          <option value={NEW_PLAYLIST}>+ New playlist…</option>
        </select>
      </div>
      {createFailed && <p className="mt-1 text-red-300">Couldn't create the playlist. Try again.</p>}
    </div>
  );
}
