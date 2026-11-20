function PreviewButton({ track, artUrl, preview, onTogglePreview }) {
  const { playing, loading, unavailable } = preview;
  const label = `${playing ? "Pause" : "Play"} preview of ${track.name}`;

  return (
    <button
      type="button"
      onClick={onTogglePreview}
      disabled={unavailable}
      aria-label={label}
      title={unavailable ? "No preview available" : label}
      className="group/art relative w-14 h-14 flex-shrink-0 overflow-hidden rounded disabled:cursor-not-allowed"
    >
      {artUrl ? (
        <img src={artUrl} alt={`${track.name} album art`} className="w-full h-full object-cover" />
      ) : (
        <div className="w-full h-full bg-white/10" aria-hidden="true" />
      )}
      {!unavailable && (
        <span
          aria-hidden="true"
          className={`absolute inset-0 flex items-center justify-center bg-black/50 text-lg text-white transition-opacity ${
            playing || loading ? "opacity-100" : "opacity-0 group-hover/art:opacity-100"
          }`}
        >
          {loading ? (
            <span className="h-5 w-5 animate-spin rounded-full border-2 border-white/30 border-t-white" />
          ) : playing ? (
            "❚❚"
          ) : (
            "▶"
          )}
        </span>
      )}
    </button>
  );
}

const IDLE_PREVIEW = { playing: false, loading: false, unavailable: false, progress: 0 };

export default function TrackRow({
  track,
  preview = IDLE_PREVIEW,
  onTogglePreview = () => {},
  added = false,
  adding = false,
  addFailed = false,
  onAdd = () => {},
  menu = null,
}) {
  const artUrl = track.album?.images?.[0]?.url;

  return (
    <li className="group relative flex items-center gap-4 rounded-lg p-3 hover:bg-white/5 transition-colors">
      <PreviewButton track={track} artUrl={artUrl} preview={preview} onTogglePreview={onTogglePreview} />

      <div className="min-w-0 flex-1">
        <p className="font-medium truncate">{track.name}</p>
        <p className="text-sm text-gray-400 truncate">{track.artists?.map((artist) => artist.name).join(", ")}</p>
        {track.reason && (
          <p className="mt-1 text-sm text-[#1DB954]/90">
            <span aria-hidden="true">✦ </span>
            {track.reason}
          </p>
        )}
        {addFailed && <p className="mt-1 text-sm text-red-300">Couldn't add this song. Try again.</p>}
      </div>

      <button
        type="button"
        onClick={onAdd}
        disabled={added || adding}
        className={`flex-shrink-0 rounded-full px-4 py-2 text-sm font-semibold transition-colors ${
          added ? "bg-white/10 text-[#1DB954] cursor-default" : "bg-[#1DB954] text-black hover:bg-[#1ed760]"
        }`}
      >
        {added ? "✓ Added" : adding ? "Adding…" : "Add"}
      </button>

      {menu}

      {preview.playing && (
        <div
          className="absolute bottom-0 left-3 h-0.5 rounded-full bg-[#1DB954]"
          style={{ width: `calc((100% - 1.5rem) * ${preview.progress})` }}
        />
      )}
    </li>
  );
}
