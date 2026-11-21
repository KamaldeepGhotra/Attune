import DiscoverySwitch from "../components/DiscoverySwitch";
import Feed from "../components/Feed";
import useStoredState from "../hooks/useStoredState";

export default function GrowPlaylist({ discovery, appliedDiscovery, onDiscoveryChange, playlistsApi, onSessionExpired }) {
  const [storedId, setPlaylistId] = useStoredState("attune.growPlaylist", "");
  const playlists = playlistsApi.playlists;
  // Only grow a playlist that still exists.
  const playlistId = playlists?.some((playlist) => playlist.id === storedId) ? storedId : "";
  const playlist = playlists?.find((item) => item.id === playlistId);

  return (
    <section>
      <div className="mb-6">
        <h1 className="text-3xl font-bold tracking-tight">Grow a playlist</h1>
        <p className="mt-1 text-gray-400">Songs that belong in one of your playlists. Add puts them straight in.</p>
      </div>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <select
          aria-label="Playlist to grow"
          value={playlistId}
          onChange={(event) => setPlaylistId(event.target.value)}
          className="max-w-full rounded-full bg-white/10 px-4 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-[#1DB954]"
        >
          <option value="">{playlists === null ? "Loading playlists…" : "Choose a playlist…"}</option>
          {playlists?.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} ({item.track_count} {item.track_count === 1 ? "song" : "songs"})
            </option>
          ))}
        </select>
        <DiscoverySwitch value={discovery} onChange={onDiscoveryChange} />
      </div>
      {playlist ? (
        <Feed
          params={{ tab: "playlist", playlist_id: playlist.id, discovery: appliedDiscovery }}
          addToId={playlist.id}
          onNeedPlaylist={() => {}}
          playlistsApi={playlistsApi}
          onSessionExpired={onSessionExpired}
        />
      ) : (
        <p className="rounded-xl border border-white/10 bg-white/[0.03] p-8 text-center text-gray-300">Pick a playlist to grow</p>
      )}
    </section>
  );
}
