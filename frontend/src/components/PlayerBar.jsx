import { usePlayer } from "../player/PlayerContext";

// Fixed at the bottom once a preview plays, so people can listen through the feed song by song.
export default function PlayerBar() {
  const player = usePlayer();
  const track = player.current;
  if (!track) return null;

  const playing = player.playingId === track.id;
  const art = track.album?.images?.[0]?.url;

  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-white/10 bg-[#121212]/95 backdrop-blur">
      <div className="h-0.5 bg-white/10">
        <div className="h-full bg-[#1DB954]" style={{ width: `${playing ? player.progress * 100 : 0}%` }} />
      </div>
      <div className="mx-auto flex max-w-4xl items-center gap-3 px-4 py-2.5 sm:px-6">
        {art ? <img src={art} alt="" className="h-11 w-11 rounded object-cover" /> : <div className="h-11 w-11 rounded bg-white/10" />}
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{track.name}</p>
          <p className="truncate text-xs text-gray-400">{track.artists?.map((artist) => artist.name).join(", ")}</p>
        </div>
        <button
          type="button"
          aria-label={playing ? "Pause" : "Play"}
          onClick={() => player.toggle(track)}
          className="flex h-10 w-10 items-center justify-center rounded-full bg-white text-black hover:scale-105"
        >
          {player.loadingId === track.id ? (
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-black/20 border-t-black" />
          ) : playing ? (
            "❚❚"
          ) : (
            "▶"
          )}
        </button>
        <button type="button" aria-label="Next" onClick={player.next} className="rounded-full px-3 py-2 text-lg text-gray-300 hover:text-white">
          ⏭
        </button>
      </div>
    </div>
  );
}
