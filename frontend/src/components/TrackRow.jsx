export default function TrackRow({ track }) {
  const artUrl = track.album?.images?.[0]?.url;
  const spotifyUrl = track.external_urls?.spotify;

  return (
    <li className="group flex items-center gap-4 rounded-lg p-3 hover:bg-white/5 transition-colors">
      {artUrl ? (
        <img src={artUrl} alt={`${track.name} album art`} className="w-14 h-14 rounded object-cover flex-shrink-0" />
      ) : (
        <div className="w-14 h-14 rounded bg-white/10 flex-shrink-0" aria-hidden="true" />
      )}

      <div className="min-w-0 flex-1">
        <p className="font-medium truncate">{track.name}</p>
        <p className="text-sm text-gray-400 truncate">{track.artists?.map((artist) => artist.name).join(", ")}</p>
        {track.reason && (
          <p className="mt-1 text-sm text-[#1DB954]/90">
            <span aria-hidden="true">✦ </span>
            {track.reason}
          </p>
        )}
      </div>

      {spotifyUrl && (
        <a
          href={spotifyUrl}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`Open ${track.name} in Spotify`}
          className="flex-shrink-0 rounded-full bg-[#1DB954] px-4 py-2 text-sm font-semibold text-black hover:bg-[#1ed760] transition-colors"
        >
          Open
        </a>
      )}
    </li>
  );
}
