export default function Header({ user, onRefresh, onLogout }) {
  return (
    <header className="sticky top-0 z-10 border-b border-white/10 bg-black/80 backdrop-blur">
      <div className="max-w-3xl mx-auto flex items-center justify-between px-6 h-16">
        <span className="text-xl font-bold tracking-tight">
          <span className="text-[#1DB954]">♪</span> Attune
        </span>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onRefresh}
            className="rounded-full border border-white/20 px-4 py-1.5 text-sm font-medium hover:border-white hover:bg-white/10 transition-colors"
          >
            ↻ Refresh
          </button>

          <div className="flex items-center gap-2 rounded-full bg-white/10 py-1 pl-1 pr-3">
            {user.image_url ? (
              <img src={user.image_url} alt={user.display_name} className="w-7 h-7 rounded-full object-cover" />
            ) : (
              <span
                aria-hidden="true"
                className="w-7 h-7 rounded-full bg-[#1DB954] text-black text-sm font-bold flex items-center justify-center"
              >
                {user.display_name.charAt(0).toUpperCase()}
              </span>
            )}
            <span className="text-sm font-medium">{user.display_name}</span>
          </div>

          <button
            type="button"
            onClick={onLogout}
            className="text-sm text-gray-400 hover:text-white transition-colors"
          >
            Log out
          </button>
        </div>
      </div>
    </header>
  );
}
