// A labelled row of choices where exactly one is on.
export default function OptionSwitch({ label, options, value, onChange }) {
  return (
    <div className="w-full text-sm sm:flex sm:w-auto sm:items-center sm:gap-3">
      <span className="sr-only text-gray-400 sm:not-sr-only">{label}</span>
      <div className="flex rounded-full bg-white/[0.07] p-1">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
            className={`flex-1 whitespace-nowrap rounded-full px-3 py-1.5 sm:flex-none sm:py-1 font-medium transition-colors ${
              value === option.value ? "bg-white text-black" : "text-gray-300 hover:text-white"
            }`}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}
