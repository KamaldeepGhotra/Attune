import OptionSwitch from "./OptionSwitch";

const SOURCES = [
  { value: "both", label: "Both" },
  { value: "new", label: "New artists" },
  { value: "known", label: "Artists you know" },
];

// Whose songs to suggest: artists new to the user, unsaved songs by artists they already like, or both.
export default function SourceSwitch({ value, onChange }) {
  return <OptionSwitch label="Show" options={SOURCES} value={value} onChange={onChange} />;
}
