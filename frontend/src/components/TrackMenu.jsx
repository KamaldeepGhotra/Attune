import { useEffect, useRef, useState } from "react";

import NewPlaylistForm from "./NewPlaylistForm";

const ITEM_CLASS =
  "block w-full truncate px-4 py-2 text-left text-sm text-gray-200 hover:bg-white/10 disabled:cursor-default disabled:text-gray-500 disabled:hover:bg-transparent";

export default function TrackMenu({ track, playlists, excludeId, isAdded, isPending = () => false, onAdd, onCreate }) {
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const containerRef = useRef(null);

  const close = () => {
    setOpen(false);
    setCreating(false);
  };

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => event.key === "Escape" && close();
    const onMouseDown = (event) => {
      if (!containerRef.current?.contains(event.target)) close();
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onMouseDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onMouseDown);
    };
  }, [open]);

  const otherPlaylists = (playlists ?? []).filter((playlist) => playlist.id !== excludeId);
  // Songs without a known Spotify ID open a Spotify search instead (a link, so it costs no API calls).
  const searchTerms = [track.name, track.artists?.[0]?.name].filter(Boolean).join(" ");
  const spotifyUrl = track.external_urls?.spotify || `https://open.spotify.com/search/${encodeURIComponent(searchTerms)}`;

  return (
    <div ref={containerRef} className="relative flex-shrink-0">
      <button
        type="button"
        aria-label={`More options for ${track.name}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => (open ? close() : setOpen(true))}
        className="rounded-full px-2 py-1 text-xl leading-none text-gray-400 hover:bg-white/10 hover:text-white"
      >
        ⋯
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 top-full z-20 mt-1 max-h-80 w-64 overflow-y-auto rounded-lg border border-white/10 bg-[#282828] py-1 shadow-xl"
        >
          {creating ? (
            <div className="p-3">
              <NewPlaylistForm
                onCreate={(name) => {
                  close();
                  onCreate(name);
                }}
                onCancel={() => setCreating(false)}
              />
            </div>
          ) : (
            <>
              {otherPlaylists.map((playlist) => {
                const added = isAdded(playlist.id);
                return (
                  <button
                    key={playlist.id}
                    type="button"
                    role="menuitem"
                    disabled={added || isPending(playlist.id)}
                    onClick={() => {
                      close();
                      onAdd(playlist.id);
                    }}
                    className={ITEM_CLASS}
                  >
                    {added ? `✓ Added to ${playlist.name}` : `Add to ${playlist.name}`}
                  </button>
                );
              })}
              <button type="button" role="menuitem" onClick={() => setCreating(true)} className={ITEM_CLASS}>
                + New playlist…
              </button>
              {spotifyUrl && (
                <a
                  role="menuitem"
                  href={spotifyUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={close}
                  className={`${ITEM_CLASS} border-t border-white/10`}
                >
                  Open in Spotify
                </a>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
