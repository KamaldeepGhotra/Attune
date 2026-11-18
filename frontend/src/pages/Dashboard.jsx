import { useEffect, useState } from "react";

import { fetchRecommendations } from "../api/client";
import TastePanel from "../components/TastePanel";
import TrackRow from "../components/TrackRow";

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

  useEffect(() => {
    let cancelled = false;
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
  }, [query, refreshKey, attempt, onSessionExpired]);

  return (
    <main className="max-w-3xl mx-auto px-6 py-10">
      <h1 className="mb-6 text-4xl font-bold tracking-tight">Discover</h1>

      <TastePanel onSubmit={setQuery} disabled={state.status === "loading"} />

      <div className="mb-6">
        {state.status === "loaded" && <Subtitle data={state.data} />}
        {state.status === "loading" && <p className="text-gray-400">Finding songs you'll like — this takes a few seconds.</p>}
      </div>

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
              <TrackRow key={track.id} track={track} />
            ))}
          </ul>
        ))}
    </main>
  );
}
