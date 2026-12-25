import { useEffect, useState } from "react";

import { fetchLibraryStatus } from "../api/client";

const CHECK_EVERY_MS = 5000;

// Whether the server is reading the user's Spotify library right now. Stops checking once it isn't.
export default function useLibrarySyncing() {
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    let timer;
    let gone = false;
    const check = () =>
      fetchLibraryStatus()
        .then(({ status }) => {
          if (gone) return;
          setSyncing(status === "running");
          if (status === "running") timer = setTimeout(check, CHECK_EVERY_MS);
        })
        .catch(() => !gone && setSyncing(false)); // only a hint, so a failed check just hides it
    check();
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, []);

  return syncing;
}
