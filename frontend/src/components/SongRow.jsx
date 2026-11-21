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
      className="group/art relative h-16 w-16 flex-shrink-0 overflow-hidden rounded-md disabled:cursor-not-allowed"
    >
      {artUrl ? (
        <img src={artUrl} alt={`${track.name} album art`} className="h-full w-full object-cover" />
      ) : (
        <div className="h-full w-full bg-white/10" aria-hidden="true" />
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

export default function SongRow({
  track,
  preview = IDLE_PREVIEW,
  onTogglePreview = () => {},
  added = false,
  adding = false,
  addError = null,
  onAdd = () => {},
  onReject = () => {},
  menu = null,
}) {
  const artUrl = track.album?.images?.[0]?.url;

  return (
    <li className="group relative flex items-center gap-4 rounded-xl p-3 transition-colors hover:bg-white/5 animate-[fadein_200ms_ease-out]">
      <PreviewButton track={track} artUrl={artUrl} preview={preview} onTogglePreview={onTogglePreview} />

      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{track.name}</p>
        <p className="truncate text-sm text-gray-400">{track.artists?.map((artist) => artist.name).join(", ")}</p>
        {track.reason && (
          <p className="mt-1 truncate text-sm text-[#1DB954]/90">
            <span aria-hidden="true">✦ </span>
            {track.reason}
          </p>
        )}
        {track.tags?.length > 0 && (
          <ul className="mt-1.5 flex flex-wrap gap-1.5" aria-label="Sound">
            {track.tags.map((tag) => (
              <li key={tag} className="rounded-full bg-white/[0.07] px-2 py-0.5 text-xs text-gray-300">
                {tag}
              </li>
            ))}
          </ul>
        )}
        {addError && <p className="mt-1 text-sm text-red-300">{addError}</p>}
      </div>

      <div className="flex flex-shrink-0 items-center gap-1">
        <button
          type="button"
          onClick={onAdd}
          disabled={added || adding}
          className={`rounded-full px-4 py-2 text-sm font-semibold transition-colors ${
            added ? "cursor-default bg-white/10 text-[#1DB954]" : "bg-[#1DB954] text-black hover:bg-[#1ed760] disabled:opacity-70"
          }`}
        >
          {added ? "✓ Added" : adding ? "Adding…" : "Add"}
        </button>
        <button
          type="button"
          onClick={onReject}
          aria-label="Not for me"
          title="Not for me"
          className="rounded-full px-2.5 py-1.5 text-lg leading-none text-gray-500 hover:bg-white/10 hover:text-white"
        >
          ✕
        </button>
        {menu}
      </div>

      {preview.playing && (
        <div
          className="absolute bottom-0 left-3 h-0.5 rounded-full bg-[#1DB954]"
          style={{ width: `calc((100% - 1.5rem) * ${preview.progress})` }}
        />
      )}
    </li>
  );
}
