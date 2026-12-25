import OptionSwitch from "./OptionSwitch";

export const PERIODS = [
  { value: "6m", label: "6 months" },
  { value: "year", label: "Last year" },
  { value: "all", label: "All time" },
];

// Which saves and plays count as the user's taste.
export default function PeriodSwitch({ value, onChange }) {
  return <OptionSwitch label="Your taste from" options={PERIODS} value={value} onChange={onChange} />;
}
