import { getLoginUrl } from "../api/client";
import { Logo } from "../components/Icons";

const FEATURES = [
  ["For You", "Songs picked from artists close to what you save and play."],
  ["Grow a playlist", "Songs that belong in a playlist you already have."],
  ["Find a vibe", "Say what you want to hear, in your own words."],
];

export default function Login() {
  const failed = new URLSearchParams(window.location.search).get("login") === "failed";

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col justify-center px-6 py-16">
      <p className="mb-10 flex items-center gap-3 text-xl font-bold tracking-tight">
        <Logo className="h-9 w-9" /> Attune
      </p>
      <h1 className="max-w-2xl text-balance text-5xl font-bold leading-[1.05] tracking-tight sm:text-6xl">Find the next song you'll save.</h1>
      <p className="mt-5 max-w-lg text-lg text-gray-400">New music based on your Spotify library, with a reason for every song.</p>
      {failed && (
        <p role="alert" className="mt-6 text-red-300">
          Spotify wasn't connected. Try again.
        </p>
      )}
      <a
        href={getLoginUrl()}
        className="mt-8 self-start rounded-full bg-accent px-8 py-3.5 font-semibold text-black transition-colors hover:bg-accent-bright"
      >
        Connect Spotify
      </a>
      <dl className="mt-16 grid gap-6 border-t border-white/10 pt-8 sm:grid-cols-3">
        {FEATURES.map(([name, description]) => (
          <div key={name}>
            <dt className="font-semibold">{name}</dt>
            <dd className="mt-1 text-sm text-gray-400">{description}</dd>
          </div>
        ))}
      </dl>
    </main>
  );
}
