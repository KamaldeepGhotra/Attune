import { useState } from "react";

import { getLoginUrl, startAsGuest } from "../api/client";
import { Logo, Spinner } from "../components/Icons";

const FEATURES = [
  ["For You", "Songs picked from artists close to the ones you already like."],
  ["Grow a playlist", "Songs that belong in a playlist you already have."],
  ["Find a vibe", "Say what you want to hear, in your own words."],
];

const GUEST_ERRORS = {
  404: "Spotify won't let us open that playlist. It has to be public, have songs in it, and be made by a person, not by Spotify.",
  422: "Paste 1 to 5 playlist links that look like https://open.spotify.com/playlist/…",
  429: "Too many people are trying Attune right now. Try again in an hour.",
  503: "Spotify is busy right now. Try again in a few minutes.",
};

function GuestForm({ onStarted }) {
  const [links, setLinks] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState(null);

  const start = (event) => {
    event.preventDefault();
    setStarting(true);
    setError(null);
    startAsGuest(links)
      .then(onStarted)
      .catch((failure) => {
        setError(GUEST_ERRORS[failure.status] ?? "Couldn't read that playlist. Try again.");
        setStarting(false);
      });
  };

  return (
    <form onSubmit={start} className="mt-8 max-w-xl">
      <label htmlFor="playlist-links" className="font-semibold">
        Paste a link to your Spotify playlist
      </label>
      <textarea
        id="playlist-links"
        rows={2}
        required
        maxLength={2000}
        placeholder="https://open.spotify.com/playlist/…"
        value={links}
        onChange={(event) => setLinks(event.target.value)}
        aria-describedby="playlist-help"
        className="mt-2 w-full rounded-2xl border border-white/10 bg-white/[0.07] px-5 py-4 text-white transition-colors placeholder:text-gray-500 focus:border-accent focus:outline-none"
      />
      <p id="playlist-help" className="mt-1 text-sm text-gray-400">
        In Spotify, open a public playlist, then Share and Copy link. Up to 5 links. No login needed, and Attune deletes your playlists after about a week.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-red-300">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={starting}
        className="mt-5 flex items-center gap-2 rounded-full bg-accent px-8 py-3.5 font-semibold text-black transition-colors hover:bg-accent-bright disabled:opacity-60"
      >
        {starting && <Spinner className="h-5 w-5" />}
        {starting ? "Reading your playlist…" : "Find new songs"}
      </button>
    </form>
  );
}

export default function Login({ onStarted }) {
  const failed = new URLSearchParams(window.location.search).get("login") === "failed";

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col justify-center px-6 py-16">
      <p className="mb-10 flex items-center gap-3 text-xl font-bold tracking-tight">
        <Logo className="h-9 w-9" /> Attune
      </p>
      <h1 className="max-w-2xl text-balance text-5xl font-bold leading-[1.05] tracking-tight sm:text-6xl">Find the next song you'll save.</h1>
      <p className="mt-5 max-w-lg text-lg text-gray-400">New music based on your Spotify playlists, with a reason for every song.</p>
      {failed && (
        <p role="alert" className="mt-6 max-w-xl text-red-300">
          Spotify wasn't connected. Only invited accounts can connect, but anyone can paste a playlist link.
        </p>
      )}
      <GuestForm onStarted={onStarted} />
      <p className="mt-6 text-sm text-gray-400">
        Invited?{" "}
        <a href={getLoginUrl()} className="font-semibold text-white underline underline-offset-4 hover:text-accent">
          Connect Spotify
        </a>{" "}
        to use your whole library and add songs to your playlists.
      </p>
      <dl className="mt-16 grid gap-6 border-t border-white/10 pt-8 sm:grid-cols-3">
        {FEATURES.map(([name, description]) => (
          <div key={name}>
            <dt className="font-semibold">{name}</dt>
            <dd className="mt-1 text-sm text-gray-400">{description}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-10 text-sm text-gray-400">
        <a href="/privacy.html" className="underline underline-offset-4 hover:text-white">
          Privacy
        </a>
      </p>
    </main>
  );
}
