import { useRef, useState } from "react";

import AddToPicker from "../components/AddToPicker";
import DiscoverySwitch from "../components/DiscoverySwitch";
import Feed from "../components/Feed";
import Pill from "../components/Pill";
import useDebouncedValue from "../hooks/useDebouncedValue";

const MIN_DESCRIPTION_LENGTH = 3;

const VIBE_GROUPS = [
  { key: "mood", label: "Mood", options: ["chill", "happy", "melancholic", "aggressive", "romantic", "energetic"] },
  { key: "energy", label: "Energy", options: ["low", "medium", "high"] },
  { key: "activity", label: "Activity", options: ["workout", "study", "relax", "party", "commute"] },
];

export default function FindVibe({ discovery, appliedDiscovery, onDiscoveryChange, playlistsApi, onSessionExpired }) {
  const [text, setText] = useState("");
  const [chips, setChips] = useState({});
  const pickerRef = useRef(null);
  // Results follow the choices as they change, after a pause, so typing doesn't fire a search (and an AI call,
  // on a free plan of ~15 a minute) per word. Very short text isn't a description yet.
  const description = text.trim().length >= MIN_DESCRIPTION_LENGTH ? text.trim() : "";
  const vibe = useDebouncedValue({ vibe: description, ...chips }, 1200);
  const hasVibe = Boolean(vibe.vibe || vibe.mood || vibe.energy || vibe.activity);

  const toggleChip = (key, option) => setChips((current) => ({ ...current, [key]: current[key] === option ? undefined : option }));

  return (
    <section>
      <div className="mb-5">
        <h1 className="text-3xl font-bold tracking-tight">Find a vibe</h1>
        <p className="mt-1 text-gray-400">Describe a moment or pick a mood. Songs update as you go.</p>
      </div>
      <div className="mb-6 space-y-4 rounded-2xl border border-white/10 bg-white/[0.03] p-5">
        <input
          type="text"
          aria-label="Describe the vibe"
          placeholder="Rainy Sunday morning, Punjabi wedding, late-night drive…"
          maxLength={200}
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="w-full rounded-full bg-white/10 px-5 py-3 text-white placeholder:text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1DB954]"
        />
        {VIBE_GROUPS.map(({ key, label, options }) => (
          <div key={key} className="flex flex-wrap items-center gap-2">
            <span className="w-16 text-xs font-semibold uppercase tracking-wider text-gray-400">{label}</span>
            {options.map((option) => (
              <Pill key={option} selected={chips[key] === option} onClick={() => toggleChip(key, option)}>
                {option}
              </Pill>
            ))}
          </div>
        ))}
      </div>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <DiscoverySwitch value={discovery} onChange={onDiscoveryChange} />
        <AddToPicker
          playlists={playlistsApi.playlists}
          value={playlistsApi.addToId}
          onChange={playlistsApi.chooseAddTo}
          onCreate={(name) => playlistsApi.create(name).then((playlist) => playlist && playlistsApi.chooseAddTo(playlist.id))}
          selectRef={pickerRef}
        />
      </div>
      {hasVibe ? (
        <Feed
          params={{ tab: "vibe", discovery: appliedDiscovery, ...vibe }}
          addToId={playlistsApi.addToId}
          onNeedPlaylist={() => pickerRef.current?.focus()}
          playlistsApi={playlistsApi}
          onSessionExpired={onSessionExpired}
        />
      ) : (
        <p className="rounded-xl border border-white/10 bg-white/[0.03] p-8 text-center text-gray-300">Describe a vibe or pick a mood</p>
      )}
    </section>
  );
}
