import { useRef } from "react";

import AddToPicker from "../components/AddToPicker";
import DiscoverySwitch from "../components/DiscoverySwitch";
import Feed from "../components/Feed";

export default function ForYou({ discovery, appliedDiscovery, onDiscoveryChange, playlistsApi, onSessionExpired, onFindVibe }) {
  const pickerRef = useRef(null);

  return (
    <section>
      <div className="mb-6">
        <h1 className="text-3xl font-bold tracking-tight">New music for you</h1>
        <p className="mt-1 text-gray-400">Artists your favourites' fans love, and you haven't found yet.</p>
      </div>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <DiscoverySwitch value={discovery} onChange={onDiscoveryChange} />
        <AddToPicker
          playlists={playlistsApi.playlists}
          value={playlistsApi.addToId}
          onChange={playlistsApi.chooseAddTo}
          onCreate={(name) => playlistsApi.create(name).then((playlist) => playlist && playlistsApi.chooseAddTo(playlist.id))}
          selectRef={pickerRef}
        />
        {playlistsApi.createFailed && <p className="w-full text-right text-sm text-red-300">Couldn't create the playlist. Try again.</p>}
      </div>
      <Feed
        params={{ tab: "for_you", discovery: appliedDiscovery }}
        addToId={playlistsApi.addToId}
        onNeedPlaylist={() => pickerRef.current?.focus()}
        playlistsApi={playlistsApi}
        onSessionExpired={onSessionExpired}
        onFindVibe={onFindVibe}
      />
    </section>
  );
}
