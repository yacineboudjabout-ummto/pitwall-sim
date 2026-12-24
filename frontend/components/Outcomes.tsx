"use client";

import type { FieldAdvice } from "@/lib/api";
import { useAddress } from "@/lib/address";
import { finishText, percent } from "@/lib/format";
import type { Loaded } from "@/lib/hooks";
import { ON_TYRE, THEME } from "@/lib/theme";
import type { ViewProps } from "./RacePage";
import { Distribution } from "./Distribution";
import { ExpectedPodium } from "./outcomes/ExpectedPodium";
import { Portrait } from "./media/Portrait";
import { Panel, Trouble, Working } from "./ui";

const LIKELY = 0.25;
/** Skips the middle shades, on which neither light nor dark numbers can be read. */
const shade = (share: number) =>
  share >= LIKELY ? Math.min(1, 0.45 + share) : share * 1.7;

/** Chance of every place for every car, before the race. */
export function Outcomes({
  race,
  driver,
  field,
  progress,
}: ViewProps & { progress: Loaded<FieldAdvice> & { retry: () => void } }) {
  const [, set] = useAddress();
  if (progress.state === "error")
    return <Trouble problem={progress.problem} retry={progress.retry} />;
  if (!field)
    return (
      <Working
        gantry
        job={progress.state === "loading" ? progress.job : undefined}
        what="Simulating every car"
      />
    );
  const rows = [...field.drivers].sort(
    (a, b) => a.outcome.position.value - b.outcome.position.value,
  );
  const places = rows[0]!.outcome.positions.length;
  const place = new Map(race.drivers.map((d, i) => [d.code, i + 1]));
  const own = rows.find((r) => r.driver === driver);
  const peak = Math.max(0.2, ...(own?.outcome.positions ?? []));
  return (
    <div className="flex flex-col gap-10">
      <div className="grid gap-x-12 gap-y-8 xl:grid-cols-[3fr_2fr]">
        <Panel
          title="Expected podium"
          note="A forecast by the engine, made before the race. Under each name: where the car really finished."
        >
          <ExpectedPodium race={race} rows={rows} />
        </Panel>
        {own && (
          <Panel
            title={`Where could ${driver} finish?`}
            note={`Usually P${own.outcome.position_p50}. In 80% of the simulated races, P${own.outcome.position_p10} to P${own.outcome.position_p90}.`}
          >
            {/* A new key per car: its chances grow in again. */}
            <Distribution
              key={driver}
              outcome={own.outcome}
              peak={peak}
              label={`Chance of each place for ${driver}`}
            />
          </Panel>
        )}
      </div>
      <Panel
        title="Where could everyone finish?"
        note="Chance of each place before the race, if every car follows the engine’s advice in turn. The brighter, the likelier. The ring is where the car really finished."
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[56rem] border-separate border-spacing-px">
            <thead className="text-sm text-mist">
              <tr>
                <th className="pr-3 text-left font-normal">Driver</th>
                {Array.from({ length: places }, (_, i) => (
                  <th key={i} className="font-normal">
                    {i + 1}
                  </th>
                ))}
                <th className="pl-3 text-right font-normal">Podium</th>
                <th className="pl-3 text-right font-normal">Points</th>
                <th className="pl-3 text-right font-normal">Really</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const car = race.drivers.find((d) => d.code === r.driver)!;
                return (
                  <tr
                    key={r.driver}
                    className={r.driver === driver ? "bg-rail" : ""}
                  >
                    <th className="pr-3 text-left">
                      <button
                        type="button"
                        className="flex min-h-6 cursor-pointer items-center gap-2 font-bold underline-offset-4 hover:underline"
                        onClick={() => set({ driver: r.driver })}
                      >
                        <Portrait driver={car} size={28} />
                        {r.driver}
                      </button>
                    </th>
                    {r.outcome.positions.map((share, i) => (
                      <td
                        key={i}
                        title={`${r.driver}, P${i + 1}: ${(share * 100).toFixed(1)}%`}
                        className="h-7 text-center text-xs"
                        style={{
                          background: `color-mix(in srgb, var(--call) ${shade(share) * 100}%, transparent)`,
                          color: share >= LIKELY ? ON_TYRE : THEME.chalk,
                          outline:
                            place.get(r.driver) === i + 1
                              ? `2px solid ${THEME.chalk}`
                              : undefined,
                          outlineOffset: -2,
                        }}
                      >
                        {share >= 0.095 ? Math.round(share * 100) : ""}
                      </td>
                    ))}
                    <td className="pl-3 text-right">
                      {percent(r.outcome.podium.value)}
                    </td>
                    <td className="pl-3 text-right">
                      {percent(r.outcome.in_points.value)}
                    </td>
                    <td className="pl-3 text-right font-bold">
                      {finishText(car)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="max-w-prose text-sm text-mist">
          Numbers are percentages, shown from 10% up. The pale area on the right
          is mostly retirements: a car that stops is placed last.
        </p>
      </Panel>
    </div>
  );
}
