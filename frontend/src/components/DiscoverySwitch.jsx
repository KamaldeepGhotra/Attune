import OptionSwitch from "./OptionSwitch";

const LEVELS = [
  { value: "familiar", label: "Familiar" },
  { value: "mix", label: "Mix" },
  { value: "hidden", label: "Hidden gems" },
];

// How far from the mainstream to go.
export default function DiscoverySwitch({ value, onChange }) {
  return <OptionSwitch label="Discovery" options={LEVELS} value={value} onChange={onChange} />;
}
