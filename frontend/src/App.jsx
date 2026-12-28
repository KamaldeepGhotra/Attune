import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { fetchMe, logout } from "./api/client";
import DiscoverySwitch from "./components/DiscoverySwitch";
import { Spinner } from "./components/Icons";
import Message from "./components/Message";
import PlayerBar from "./components/PlayerBar";
import SourceSwitch from "./components/SourceSwitch";
import TopBar, { TABS } from "./components/TopBar";
import useDebouncedValue from "./hooks/useDebouncedValue";
import { FeedCacheContext } from "./hooks/useFeed";
import useLibrarySyncing from "./hooks/useLibrarySyncing";
import usePlaylists from "./hooks/usePlaylists";
import useStoredState from "./hooks/useStoredState";
import FindVibe from "./pages/FindVibe";
import ForYou from "./pages/ForYou";
import GrowPlaylist from "./pages/GrowPlaylist";
import Login from "./pages/Login";
import { PlayerProvider } from "./player/PlayerContext";

const PAGES = { for_you: ForYou, playlist: GrowPlaylist, vibe: FindVibe };
const DISCOVERY_LEVELS = ["familiar", "mix", "hidden"];
const SOURCES = ["both", "new", "known"];

function Discover({ user, onLogout, onSessionExpired }) {
  const [tab, setTab] = useStoredState("attune.tab", "for_you", (value) => TABS.some((item) => item.id === value));
  const [discovery, setDiscovery] = useStoredState("attune.discovery", "mix", (value) => DISCOVERY_LEVELS.includes(value));
  const [source, setSource] = useStoredState("attune.source", "both", (value) => SOURCES.includes(value));
  // Clicking through the switches quickly only loads songs for the settings the user settles on.
  const feedSettings = useDebouncedValue({ discovery, source }, 500);
  const playlistsApi = usePlaylists(onSessionExpired, Boolean(user.guest));
  // Kept here, not in the tabs, so leaving a tab and coming back finds it as it was.
  const [vibeInput, setVibeInput] = useState({ text: "", chips: {} });
  const [feedCache] = useState(() => new Map());
  const syncing = useLibrarySyncing();
  const Page = PAGES[tab];

  const scrolledTo = useRef({});
  const changeTab = (next) => {
    scrolledTo.current[tab] = window.scrollY;
    setTab(next);
  };
  useLayoutEffect(() => {
    window.scrollTo(0, scrolledTo.current[tab] ?? 0);
  }, [tab]);

  return (
    <div className="min-h-screen">
      <TopBar user={user} tab={tab} onTabChange={changeTab} onLogout={onLogout} />
      <main className="mx-auto max-w-5xl px-4 pb-32 pt-8 sm:px-6 sm:pt-10">
        {syncing && (
          <p role="status" className="mb-6 flex items-center gap-3 rounded-xl bg-white/5 px-4 py-3 text-sm text-gray-300">
            <Spinner className="h-4 w-4 flex-shrink-0 text-accent" />
            {user.guest ? "Listening through your playlists." : "Reading your Spotify library."} Suggestions get closer to your taste once it's done.
          </p>
        )}
        <FeedCacheContext.Provider value={feedCache}>
          <Page
            switches={
              <div className="flex w-full flex-wrap gap-x-6 gap-y-3 sm:w-auto">
                <SourceSwitch value={source} onChange={setSource} />
                <DiscoverySwitch value={discovery} onChange={setDiscovery} />
              </div>
            }
            feedSettings={feedSettings}
            playlistsApi={playlistsApi}
            onSessionExpired={onSessionExpired}
            onFindVibe={() => changeTab("vibe")}
            vibeInput={vibeInput}
            onVibeInputChange={setVibeInput}
          />
        </FeedCacheContext.Provider>
      </main>
      <PlayerBar />
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(undefined);
  const [unreachable, setUnreachable] = useState(false);

  const checkLogin = useCallback(() => {
    setUnreachable(false);
    fetchMe()
      .then((me) => {
        // Drop ?login=failed left over from an earlier attempt.
        if (window.location.search) window.history.replaceState(null, "", window.location.pathname);
        setUser(me);
      })
      .catch((error) => {
        // Only "not logged in" and "no such user" mean Login; anything else is a problem that may pass.
        if (error.status === 401 || error.status === 404) setUser(null);
        else setUnreachable(true);
      });
  }, []);

  useEffect(checkLogin, [checkLogin]);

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
      <main className="flex min-h-screen items-center justify-center px-4">
        {unreachable ? (
          <Message alert title="Couldn't reach Attune or Spotify" action="Try again" onAction={checkLogin}>
            This usually passes in a minute.
          </Message>
        ) : (
          <Spinner className="h-10 w-10 text-accent" />
        )}
      </main>
    );
  }

  if (user === null) {
    return <Login onStarted={checkLogin} />;
  }

  return (
    <PlayerProvider>
      <Discover user={user} onLogout={handleLogout} onSessionExpired={handleSessionExpired} />
    </PlayerProvider>
  );
}
