import { useEffect, useRef, useState } from "react";

import { MoreIcon } from "./Icons";
import NewPlaylistForm from "./NewPlaylistForm";

const ITEM_CLASS =
  "block w-full truncate px-4 py-2 text-left text-sm text-gray-200 hover:bg-white/10 disabled:cursor-default disabled:text-gray-500 disabled:hover:bg-transparent";

const MENU_SPACE = 420; // the tallest menu, plus the player bar

// Songs without a known Spotify ID open a Spotify search instead (a link, so it costs no API calls).
export function spotifyLink(track) {
  const searchTerms = [track.name, track.artists?.[0]?.name].filter(Boolean).join(" ");
  return track.external_urls?.spotify || `https://open.spotify.com/search/${encodeURIComponent(searchTerms)}`;
}

// asking: Add was pressed with no playlist chosen, so the menu opens by itself to ask for one.
export default function TrackMenu({
  track,
  playlists,
  excludeId,
  isAdded,
  isPending = () => false,
  onAdd,
  onCreate,
  asking = false,
  onAskingDone = () => {},
}) {
  const [opened, setOpened] = useState(false);
  const [upwards, setUpwards] = useState(false);
  const open = opened || asking;
  const [creating, setCreating] = useState(false);
  const containerRef = useRef(null);

  const close = () => {
    setOpened(false);
    setCreating(false);
    if (asking) onAskingDone();
  };
  const closeRef = useRef(close);
  closeRef.current = close;

  useEffect(() => {
    if (!open) return undefined;
    // Near the bottom of the screen the menu would open out of sight, so it opens upwards instead.
    const { top, bottom } = containerRef.current.getBoundingClientRect();
    setUpwards(window.innerHeight - bottom < MENU_SPACE && top > window.innerHeight - bottom);
    const onKeyDown = (event) => event.key === "Escape" && closeRef.current();
    const onMouseDown = (event) => {
      if (!containerRef.current?.contains(event.target)) closeRef.current();
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onMouseDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onMouseDown);
    };
  }, [open]);

  const otherPlaylists = (playlists ?? []).filter((playlist) => playlist.id !== excludeId);
  const spotifyUrl = spotifyLink(track);

  return (
    <div ref={containerRef} className="relative flex-shrink-0">
      <button
        type="button"
        aria-label={`More options for ${track.name}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => (open ? close() : setOpened(true))}
        className="rounded-full p-2 text-gray-400 transition-colors hover:bg-white/10 hover:text-white"
      >
        <MoreIcon />
      </button>

      {open && (
        <div
          role="menu"
          className={`absolute right-0 z-30 max-h-80 w-64 overflow-y-auto rounded-xl border border-white/10 bg-raised py-1 shadow-2xl ${
            upwards ? "bottom-full mb-1" : "top-full mt-1"
          }`}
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
              {asking && <p className="px-4 py-2 text-xs text-gray-400">Where should songs go? You can change this later.</p>}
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
