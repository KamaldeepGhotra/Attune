import { useState } from "react";

import NewPlaylistForm from "./NewPlaylistForm";

const NEW_PLAYLIST = "__new__";

export default function AddToPicker({ playlists, value, onChange, onCreate, selectRef }) {
  const [creating, setCreating] = useState(false);

  if (creating) {
    return (
      <NewPlaylistForm
        onCreate={(name) => {
          setCreating(false);
          onCreate(name);
        }}
        onCancel={() => setCreating(false)}
      />
    );
  }

  return (
    <div className="flex items-center gap-2 text-sm">
      <span className="text-gray-400" aria-hidden="true">
        Add to
      </span>
      <select
        ref={selectRef}
        aria-label="Add to"
        value={value}
        onChange={(event) =>
          event.target.value === NEW_PLAYLIST ? setCreating(true) : onChange(event.target.value)
        }
        className="max-w-56 rounded-full bg-white/10 px-3 py-1 text-white focus:outline-none focus:ring-2 focus:ring-[#1DB954]"
      >
        <option value="">{playlists === null ? "Loading playlists…" : "Choose a playlist…"}</option>
        {playlists?.map((playlist) => (
          <option key={playlist.id} value={playlist.id}>
            {playlist.name}
          </option>
        ))}
        <option value={NEW_PLAYLIST}>+ New playlist…</option>
      </select>
    </div>
  );
}
