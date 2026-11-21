export default function Pill({ selected, onClick, children }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`rounded-full px-3 py-1 text-sm capitalize transition-colors ${
        selected ? "bg-[#1DB954] font-semibold text-black" : "bg-white/10 text-gray-200 hover:bg-white/20"
      }`}
    >
      {children}
    </button>
  );
}
