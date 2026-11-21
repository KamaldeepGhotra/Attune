import { useCallback, useEffect, useState } from "react";

import { fetchMe, logout } from "./api/client";
import PlayerBar from "./components/PlayerBar";
import TopBar, { TABS } from "./components/TopBar";
import useDebouncedValue from "./hooks/useDebouncedValue";
import usePlaylists from "./hooks/usePlaylists";
import useStoredState from "./hooks/useStoredState";
import FindVibe from "./pages/FindVibe";
import ForYou from "./pages/ForYou";
import GrowPlaylist from "./pages/GrowPlaylist";
import Login from "./pages/Login";
import { PlayerProvider } from "./player/PlayerContext";

const PAGES = { for_you: ForYou, playlist: GrowPlaylist, vibe: FindVibe };
const DISCOVERY_LEVELS = ["familiar", "mix", "hidden"];

function Discover({ user, onLogout, onSessionExpired }) {
  const [tab, setTab] = useStoredState("attune.tab", "for_you", (value) => TABS.some((item) => item.id === value));
  const [discovery, setDiscovery] = useStoredState("attune.discovery", "mix", (value) => DISCOVERY_LEVELS.includes(value));
  // Clicking through the Discovery levels quickly only loads songs for the one the user settles on.
  const appliedDiscovery = useDebouncedValue(discovery, 500);
  const playlistsApi = usePlaylists(onSessionExpired);
  const Page = PAGES[tab];

  return (
    <div className="min-h-screen bg-black text-white">
      <TopBar user={user} tab={tab} onTabChange={setTab} onLogout={onLogout} />
      <main className="mx-auto max-w-4xl px-4 pb-32 pt-8 sm:px-6">
        <Page
          discovery={discovery}
          appliedDiscovery={appliedDiscovery}
          onDiscoveryChange={setDiscovery}
          playlistsApi={playlistsApi}
          onSessionExpired={onSessionExpired}
          onFindVibe={() => setTab("vibe")}
        />
      </main>
      <PlayerBar />
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(undefined);

  useEffect(() => {
    fetchMe()
      .then(setUser)
      .catch(() => setUser(null));
  }, []);

  const handleSessionExpired = useCallback(() => setUser(null), []);

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      setUser(null);
    }
  };

  if (user === undefined) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-black">
        <div className="h-10 w-10 animate-spin rounded-full border-4 border-white/20 border-t-[#1DB954]" />
      </main>
    );
  }

  if (user === null) {
    return <Login />;
  }

  return (
    <PlayerProvider>
      <Discover user={user} onLogout={handleLogout} onSessionExpired={handleSessionExpired} />
    </PlayerProvider>
  );
}
