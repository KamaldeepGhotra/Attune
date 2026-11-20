import { useState } from "react";

export default function NewPlaylistForm({ onCreate, onCancel }) {
  const [name, setName] = useState("");
  const trimmed = name.trim();

  const handleSubmit = (event) => {
    event.preventDefault();
    if (trimmed) onCreate(trimmed);
  };

  return (
    <form onSubmit={handleSubmit} className="flex items-center gap-2">
      <input
        type="text"
        aria-label="New playlist name"
        placeholder="Playlist name"
        maxLength={100}
        autoFocus
        value={name}
        onChange={(event) => setName(event.target.value)}
        onKeyDown={(event) => event.key === "Escape" && onCancel()}
        className="min-w-0 flex-1 rounded-full bg-white/10 px-3 py-1 text-sm text-white placeholder:text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1DB954]"
      />
      <button
        type="submit"
        disabled={!trimmed}
        className="rounded-full bg-[#1DB954] px-3 py-1 text-sm font-semibold text-black disabled:cursor-not-allowed disabled:opacity-50"
      >
        Create
      </button>
      <button type="button" onClick={onCancel} className="text-sm text-gray-400 hover:text-white">
        Cancel
      </button>
    </form>
  );
}
