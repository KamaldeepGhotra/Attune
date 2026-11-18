import { useEffect, useState } from "react";

import { fetchPlaylists } from "../api/client";

const BASED_ON_OPTIONS = [
  { value: "recent", label: "Recent" },
  { value: "all_time", label: "All-time" },
  { value: "playlist", label: "Playlist" },
];

const VIBE_GROUPS = [
  { key: "mood", label: "Mood", options: ["chill", "happy", "melancholic", "aggressive", "romantic", "energetic"] },
  { key: "energy", label: "Energy", options: ["low", "medium", "high"] },
  { key: "activity", label: "Activity", options: ["workout", "study", "relax", "party", "commute"] },
];

function Pill({ selected, onClick, children }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`rounded-full px-3 py-1 text-sm capitalize transition-colors ${
        selected ? "bg-[#1DB954] text-black font-semibold" : "bg-white/10 text-gray-200 hover:bg-white/20"
      }`}
    >
      {children}
    </button>
  );
}

export default function TastePanel({ onSubmit, disabled }) {
  const [basedOn, setBasedOn] = useState("recent");
  const [playlistId, setPlaylistId] = useState("");
  const [playlists, setPlaylists] = useState(null);
  const [vibeChoices, setVibeChoices] = useState({});
  const [vibeText, setVibeText] = useState("");

  useEffect(() => {
    fetchPlaylists()
      .then(setPlaylists)
      .catch(() => setPlaylists([]));
  }, []);

  const toggleChoice = (key, option) =>
    setVibeChoices((choices) => ({ ...choices, [key]: choices[key] === option ? undefined : option }));

  const needsPlaylist = basedOn === "playlist" && !playlistId;

  const handleSubmit = (event) => {
    event.preventDefault();
    const query = { based_on: basedOn };
    if (basedOn === "playlist") query.playlist_id = playlistId;
    for (const { key } of VIBE_GROUPS) {
      if (vibeChoices[key]) query[key] = vibeChoices[key];
    }
    if (vibeText.trim()) query.vibe = vibeText.trim();
    onSubmit(query);
  };

  return (
    <form onSubmit={handleSubmit} className="mb-8 space-y-5 rounded-xl border border-white/10 bg-white/[0.03] p-5">
      <div>
        <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">Based on</p>
        <div className="flex flex-wrap items-center gap-2">
          {BASED_ON_OPTIONS.map(({ value, label }) => (
            <Pill key={value} selected={basedOn === value} onClick={() => setBasedOn(value)}>
              {label}
            </Pill>
          ))}
          {basedOn === "playlist" && (
            <select
              aria-label="Playlist"
              value={playlistId}
              onChange={(event) => setPlaylistId(event.target.value)}
              className="rounded-full bg-white/10 px-3 py-1 text-sm text-white"
            >
              <option value="">{playlists === null ? "Loading playlists…" : "Choose a playlist…"}</option>
              {playlists?.map((playlist) => (
                <option key={playlist.id} value={playlist.id}>
                  {playlist.name} ({playlist.track_count} {playlist.track_count === 1 ? "song" : "songs"})
                </option>
              ))}
            </select>
          )}
        </div>
        {basedOn === "playlist" && playlists?.length === 0 && (
          <p className="mt-2 text-sm text-gray-400">No playlists of your own found. Spotify only shares songs from playlists you created.</p>
        )}
      </div>

      {VIBE_GROUPS.map(({ key, label, options }) => (
        <div key={key}>
          <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
            {label} <span className="font-normal normal-case tracking-normal">(optional)</span>
          </p>
          <div className="flex flex-wrap gap-2">
            {options.map((option) => (
              <Pill key={option} selected={vibeChoices[key] === option} onClick={() => toggleChoice(key, option)}>
                {option}
              </Pill>
            ))}
          </div>
        </div>
      ))}

      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          type="text"
          aria-label="Describe the vibe"
          placeholder="Describe the vibe (optional): rainy day, late-night drive…"
          maxLength={200}
          value={vibeText}
          onChange={(event) => setVibeText(event.target.value)}
          className="flex-1 rounded-full bg-white/10 px-4 py-2 text-sm text-white placeholder:text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1DB954]"
        />
        <button
          type="submit"
          disabled={disabled || needsPlaylist}
          className="rounded-full bg-[#1DB954] px-6 py-2 text-sm font-semibold text-black hover:bg-[#1ed760] disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
        >
          {disabled ? "Finding…" : "Find songs"}
        </button>
      </div>
    </form>
  );
}
