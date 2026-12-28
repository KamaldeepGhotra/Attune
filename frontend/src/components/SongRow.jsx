import { CheckIcon, CloseIcon, MusicIcon, PauseIcon, PlayIcon, PlusIcon, Spinner } from "./Icons";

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
      className="group/art relative h-16 w-16 flex-shrink-0 overflow-hidden rounded-lg bg-white/10 disabled:cursor-not-allowed sm:h-[4.5rem] sm:w-[4.5rem]"
    >
      {artUrl ? (
        <img src={artUrl} alt={`${track.name} album art`} loading="lazy" className="h-full w-full object-cover" />
      ) : (
        <span className="flex h-full w-full items-center justify-center text-gray-500">
          <MusicIcon className="h-6 w-6" />
        </span>
      )}
      {!unavailable && (
        <span
          aria-hidden="true"
          className={`absolute inset-0 flex items-center justify-center bg-black/45 text-white transition-opacity ${
            playing || loading
              ? "opacity-100"
              : "opacity-0 group-hover:opacity-100 group-focus-visible/art:opacity-100 [@media(hover:none)]:opacity-100"
          }`}
        >
          {loading ? <Spinner className="h-6 w-6" /> : playing ? <PauseIcon className="h-7 w-7" /> : <PlayIcon className="h-7 w-7" />}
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
  addLabels = ["Add", "Adding…", "Added"],
}) {
  const artUrl = track.album?.images?.[0]?.url;

  return (
    <li
      data-track-id={track.id}
      className={`group relative flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl p-3 transition-colors animate-[fadein_200ms_ease-out] sm:flex-nowrap ${
        preview.playing ? "bg-white/[0.08]" : "hover:bg-white/5"
      }`}
    >
      <PreviewButton track={track} artUrl={artUrl} preview={preview} onTogglePreview={onTogglePreview} />

      <div className="min-w-0 flex-1">
        <p className={`truncate font-semibold ${preview.playing ? "text-accent" : ""}`}>{track.name}</p>
        <p className="flex items-center gap-1.5 text-sm text-gray-300">
          {track.explicit && (
            <span title="Explicit" className="flex-shrink-0 rounded-sm bg-white/20 px-1 text-[10px] font-bold leading-4 text-gray-200">
              E
            </span>
          )}
          <span className="truncate">{track.artists?.map((artist) => artist.name).join(", ")}</span>
        </p>
        {track.reason && <p className="mt-1 line-clamp-2 text-sm text-gray-400">{track.reason}</p>}
        {addError && <p className="mt-1 text-sm text-red-300">{addError}</p>}
      </div>

      {/* On phones this drops to its own line, so the song's name gets the full width. */}
      <div className="flex w-full flex-shrink-0 items-center justify-between gap-4 sm:w-auto">
        {/* One line high: tags that don't fit wrap out of sight instead of pushing the buttons off a small screen. */}
        <ul className="flex h-[1.375rem] min-w-0 flex-wrap gap-1.5 overflow-hidden text-xs text-gray-400 sm:hidden md:flex" aria-label="Sound">
          {track.tags?.map((tag) => (
            <li key={tag} className="whitespace-nowrap rounded-full border border-white/10 px-2 py-0.5">
              {tag}
            </li>
          ))}
        </ul>
        <div className="flex flex-shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={onAdd}
            disabled={added || adding}
            className={`flex items-center gap-1.5 rounded-full border py-1.5 pl-3 pr-4 text-sm font-semibold transition-colors ${
              added ? "border-transparent text-accent" : "border-white/25 hover:border-accent hover:bg-accent hover:text-black disabled:opacity-60"
            }`}
          >
            {added ? <CheckIcon className="h-4 w-4" /> : adding ? <Spinner className="h-4 w-4" /> : <PlusIcon className="h-4 w-4" />}
            {addLabels[added ? 2 : adding ? 1 : 0]}
          </button>
          <button
            type="button"
            onClick={onReject}
            aria-label="Not for me"
            title="Not for me"
            className="rounded-full p-2 text-gray-400 transition-colors hover:bg-white/10 hover:text-white"
          >
            <CloseIcon />
          </button>
          {menu}
        </div>
      </div>

      {preview.playing && (
        <div className="absolute bottom-0 left-3 h-0.5 rounded-full bg-accent" style={{ width: `calc((100% - 1.5rem) * ${preview.progress})` }} />
      )}
    </li>
  );
}
