import { useState } from "react";

import AddToPicker from "../components/AddToPicker";
import Feed from "../components/Feed";
import { SearchIcon } from "../components/Icons";
import PageHeader from "../components/PageHeader";
import Pill from "../components/Pill";
import useDebouncedValue from "../hooks/useDebouncedValue";

const MIN_DESCRIPTION_LENGTH = 3;

const VIBE_GROUPS = [
  { key: "mood", label: "Mood", options: ["chill", "happy", "melancholic", "aggressive", "romantic", "energetic"] },
  { key: "energy", label: "Energy", options: ["low", "medium", "high"] },
  { key: "activity", label: "Activity", options: ["workout", "study", "relax", "party", "commute"] },
];
const EXAMPLES = ["Lowkey Drake", "Rainy Sunday morning", "Punjabi wedding", "Late-night drive", "Something like Frank Ocean"];

export default function FindVibe({ switches, feedSettings, playlistsApi, onSessionExpired, vibeInput, onVibeInputChange }) {
  const { text, chips } = vibeInput;
  const [submitted, setSubmitted] = useState(null);
  // Results follow the choices as they change, after a pause, so typing doesn't fire a search (and an AI call,
  // on a free plan of ~15 a minute) per word. Enter skips the pause. Very short text isn't a description yet.
  const description = text.trim().length >= MIN_DESCRIPTION_LENGTH ? text.trim() : "";
  const vibe = useDebouncedValue({ vibe: description, ...chips }, submitted === text ? 0 : 1200);
  const hasVibe = Boolean(vibe.vibe || vibe.mood || vibe.energy || vibe.activity);

  const setText = (value) => onVibeInputChange((current) => ({ ...current, text: value }));
  const toggleChip = (key, option) =>
    onVibeInputChange((current) => ({ ...current, chips: { ...current.chips, [key]: current.chips[key] === option ? undefined : option } }));

  return (
    <section>
      <PageHeader title="Find a vibe">Describe a moment, an artist or a mood. Songs update as you go.</PageHeader>
      <form
        className="relative mb-5"
        onSubmit={(event) => {
          event.preventDefault();
          setSubmitted(text);
        }}
      >
        <SearchIcon className="pointer-events-none absolute left-5 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-400" />
        <input
          type="text"
          aria-label="Describe the vibe"
          placeholder="What do you want to hear?"
          enterKeyHint="search"
          maxLength={200}
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="w-full rounded-2xl border border-white/10 bg-white/[0.07] py-4 pl-13 pr-5 text-lg text-white transition-colors placeholder:text-gray-500 focus:border-accent focus:outline-none"
        />
      </form>
      <div className="mb-6 space-y-3">
        {VIBE_GROUPS.map(({ key, label, options }) => (
          <div key={key} className="flex items-baseline gap-3">
            <span className="w-16 flex-shrink-0 text-sm text-gray-400">{label}</span>
            <div className="flex flex-wrap gap-2">
              {options.map((option) => (
                <Pill key={option} selected={chips[key] === option} onClick={() => toggleChip(key, option)}>
                  {option}
                </Pill>
              ))}
            </div>
          </div>
        ))}
      </div>
      {hasVibe ? (
        <>
          <div className="mb-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t border-white/10 pt-6">
            {switches}
            <AddToPicker playlistsApi={playlistsApi} />
          </div>
          <Feed
            params={{ tab: "vibe", ...feedSettings, ...vibe }}
            addToId={playlistsApi.addToId}
            playlistsApi={playlistsApi}
            onSessionExpired={onSessionExpired}
          />
        </>
      ) : (
        <div className="border-t border-white/10 pt-8">
          <p className="mb-3 text-sm text-gray-400">Describe a vibe or pick a mood</p>
          <ul className="flex flex-wrap gap-2">
            {EXAMPLES.map((example) => (
              <li key={example}>
                <button
                  type="button"
                  onClick={() => {
                    setText(example);
                    setSubmitted(example);
                  }}
                  className="rounded-xl bg-white/[0.07] px-4 py-2.5 text-sm font-medium transition-colors hover:bg-white/15"
                >
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
