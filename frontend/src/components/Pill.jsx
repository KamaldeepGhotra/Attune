export default function Pill({ selected, onClick, children }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`rounded-full border px-3 py-1 text-sm capitalize transition-colors ${
        selected ? "border-accent bg-accent font-semibold text-black" : "border-white/10 bg-white/5 text-gray-200 hover:border-white/30"
      }`}
    >
      {children}
    </button>
  );
}
