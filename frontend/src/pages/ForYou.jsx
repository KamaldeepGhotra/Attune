import AddToPicker from "../components/AddToPicker";
import Feed from "../components/Feed";
import PageHeader from "../components/PageHeader";
import PeriodSwitch, { PERIODS } from "../components/PeriodSwitch";
import useDebouncedValue from "../hooks/useDebouncedValue";
import useStoredState from "../hooks/useStoredState";

export default function ForYou({ switches, feedSettings, playlistsApi, onSessionExpired, onFindVibe }) {
  const [period, setPeriod] = useStoredState("attune.period", "year", (value) => PERIODS.some((item) => item.value === value));
  const appliedPeriod = useDebouncedValue(period, 500);

  return (
    <section>
      <PageHeader title="New music for you">Songs you haven't saved, from artists you love and artists you haven't found yet.</PageHeader>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        {switches}
        {!playlistsApi.guest && <PeriodSwitch value={period} onChange={setPeriod} />}
        <AddToPicker playlistsApi={playlistsApi} />
      </div>
      <Feed
        params={{ tab: "for_you", ...feedSettings, period: appliedPeriod }}
        addToId={playlistsApi.addToId}
        playlistsApi={playlistsApi}
        onSessionExpired={onSessionExpired}
        onFindVibe={onFindVibe}
      />
    </section>
  );
}
