import { useEffect, useRef, useState } from "react";

import { Logo } from "./Icons";

export const TABS = [
  { id: "for_you", label: "For You" },
  { id: "playlist", label: "Grow a playlist" },
  { id: "vibe", label: "Find a vibe" },
];

function ProfileMenu({ user, onLogout }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => {
      if (event.type === "keydown" ? event.key === "Escape" : !ref.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("keydown", close);
    document.addEventListener("mousedown", close);
    return () => {
      document.removeEventListener("keydown", close);
      document.removeEventListener("mousedown", close);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className="flex items-center gap-2 rounded-full bg-white/10 py-1 pl-1 pr-3 hover:bg-white/15"
      >
        {user.image_url ? (
          <img src={user.image_url} alt="" className="h-7 w-7 rounded-full object-cover" />
        ) : (
          <span aria-hidden="true" className="flex h-7 w-7 items-center justify-center rounded-full bg-accent text-sm font-bold text-black">
            {user.display_name.charAt(0).toUpperCase()}
          </span>
        )}
        <span className="max-w-32 truncate text-sm font-medium">{user.display_name}</span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-30 mt-2 w-40 rounded-lg border border-white/10 bg-raised py-1 shadow-xl">
          <button type="button" role="menuitem" onClick={onLogout} className="block w-full px-4 py-2 text-left text-sm hover:bg-white/10">
            {user.guest ? "Leave and delete my playlists" : "Log out"}
          </button>
        </div>
      )}
    </div>
  );
}

export default function TopBar({ user, tab, onTabChange, onLogout }) {
  return (
    <header className="sticky top-0 z-20 border-b border-white/10 bg-ink/85 backdrop-blur">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
        <span className="flex items-center gap-2.5 text-xl font-bold tracking-tight">
          <Logo /> Attune
        </span>
        <nav role="tablist" aria-label="Ways to discover" className="order-3 -mx-1 flex w-full gap-1 overflow-x-auto sm:order-none sm:w-auto">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              onClick={() => onTabChange(item.id)}
              className={`whitespace-nowrap rounded-full px-4 py-1.5 text-sm font-medium transition-colors ${
                tab === item.id ? "bg-white text-black" : "text-gray-300 hover:bg-white/10 hover:text-white"
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <div className="ml-auto">
          <ProfileMenu user={user} onLogout={onLogout} />
        </div>
      </div>
    </header>
  );
}
