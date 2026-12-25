import { usePlayer } from "../player/PlayerContext";
import { MusicIcon, NextIcon, PauseIcon, PlayIcon, Spinner } from "./Icons";

// Fixed at the bottom once a preview plays, so people can listen through the feed song by song.
export default function PlayerBar() {
  const player = usePlayer();
  const track = player.current;
  if (!track) return null;

  const playing = player.playingId === track.id;
  const unavailable = player.isUnavailable(track.id);
  const art = track.album?.images?.[0]?.url;

  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-white/10 bg-raised/95 pb-[env(safe-area-inset-bottom)] backdrop-blur">
      <div className="h-0.5 bg-white/10">
        <div className="h-full bg-accent" style={{ width: `${player.progress * 100}%` }} />
      </div>
      <div className="mx-auto flex max-w-5xl items-center gap-4 px-4 py-3 sm:px-6">
        {art ? (
          <img src={art} alt="" className="h-12 w-12 rounded-md object-cover" />
        ) : (
          <div className="flex h-12 w-12 items-center justify-center rounded-md bg-white/10 text-gray-500">
            <MusicIcon />
          </div>
        )}
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">{track.name}</p>
          <p className="truncate text-xs text-gray-400">
            {unavailable ? "No preview available" : track.artists?.map((artist) => artist.name).join(", ")}
          </p>
        </div>
        <button
          type="button"
          aria-label={playing ? "Pause" : "Play"}
          disabled={unavailable}
          onClick={() => player.toggle(track)}
          className="flex h-11 w-11 items-center justify-center rounded-full bg-white text-black transition-transform hover:scale-105 disabled:opacity-40"
        >
          {player.loadingId === track.id ? <Spinner /> : playing ? <PauseIcon /> : <PlayIcon />}
        </button>
        <button type="button" aria-label="Next" onClick={player.next} className="rounded-full p-2 text-gray-300 hover:bg-white/10 hover:text-white">
          <NextIcon />
        </button>
      </div>
    </div>
  );
}
