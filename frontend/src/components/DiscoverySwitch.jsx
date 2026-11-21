const LEVELS = [
  { value: "familiar", label: "Familiar" },
  { value: "mix", label: "Mix" },
  { value: "hidden", label: "Hidden gems" },
];

// How far from the mainstream to go.
export default function DiscoverySwitch({ value, onChange }) {
  return (
    <div className="flex items-center gap-2 text-sm">
      <span className="text-gray-400">Discovery</span>
      <div className="flex rounded-full bg-white/10 p-0.5">
        {LEVELS.map((level) => (
          <button
            key={level.value}
            type="button"
            aria-pressed={value === level.value}
            onClick={() => onChange(level.value)}
            className={`rounded-full px-3 py-1 transition-colors ${
              value === level.value ? "bg-white font-semibold text-black" : "text-gray-300 hover:text-white"
            }`}
          >
            {level.label}
          </button>
        ))}
      </div>
    </div>
  );
}
