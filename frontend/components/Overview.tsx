import type { RaceDetail } from "@/lib/api";
import { finishText, signed } from "@/lib/format";
import { FLAGS, teamColour } from "@/lib/theme";
import { Portrait } from "./media/Portrait";
import { Panel } from "./ui";

const LEVEL = {
  ok: "Good",
  degraded: "Has gaps",
  unusable: "Unusable",
  info: "Note",
};
const CHECKS: Record<string, string> = {
  laps_present: "Laps",
  lap_times: "Lap times",
  stint_coverage: "Stints",
  compounds: "Tyres",
  pit_lane_times: "Pit-lane times",
  stationary_times: "Stationary times",
  track_status: "Track status",
  grid: "Grid",
  wet_tyres: "Wet tyres",
  retirements: "Retirements",
  sources: "Sources",
  note: "Repair",
};
const STATUS = {
  sc: { name: "Safety Car", colour: FLAGS.sc },
  vsc: { name: "Virtual Safety Car", colour: FLAGS.vsc },
  red: { name: "Red flag", colour: FLAGS.red },
  yellow: { name: "Yellow flag", colour: FLAGS.yellow },
  green: { name: "Green", colour: FLAGS.green },
};

const degrees = (value: number | null) =>
  value === null ? "unknown" : `${value.toFixed(0)} °C`;

export function Overview({ race }: { race: RaceDetail }) {
  const c = race.conditions;
  const major = race.periods.filter((p) => p.status !== "yellow");
  return (
    <div className="flex flex-col gap-10">
      <Panel
        title="Flags"
        note={
          major.length
            ? major
                .map(
                  (p) =>
                    `${STATUS[p.status].name}, laps ${p.lap_start} to ${p.lap_end}`,
                )
                .join(". ") + "."
            : "No Safety Car, VSC or red flag."
        }
      >
        <FlagLine race={race} />
      </Panel>
      <div className="grid gap-10 lg:grid-cols-[3fr_2fr]">
        <Panel title="Classification">
          <Classification race={race} />
        </Panel>
        <div className="flex flex-col gap-10">
          <Panel title="Conditions">
            <dl className="grid grid-cols-2 gap-3">
              <Fact name="Air" value={degrees(c.air_c)} />
              <Fact name="Track" value={degrees(c.track_c)} />
              <Fact
                name="Track, lowest to highest"
                value={`${degrees(c.track_min_c)} to ${degrees(c.track_max_c)}`}
              />
              <Fact name="Rain" value={c.rain ? "Yes" : "None"} />
            </dl>
          </Panel>
          <Panel
            title="Data quality"
            note={
              race.summary.quality === "ok"
                ? "Good enough for the engine."
                : "Some of this race is missing or was repaired."
            }
          >
            <ul className="flex flex-col">
              {race.checks.map((check, i) => (
                <li
                  key={`${check.name}${i}`}
                  className="flex gap-3 border-t border-rail py-1.5 text-sm"
                >
                  <span
                    className={`w-20 shrink-0 font-bold ${
                      check.level === "degraded" || check.level === "unusable"
                        ? "text-alarm"
                        : check.level === "info"
                          ? "font-normal text-mist"
                          : ""
                    }`}
                  >
                    {LEVEL[check.level]}
                  </span>
                  <span>
                    {CHECKS[check.name] ?? check.name}: {check.detail}
                  </span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}

/** Every flag on a line of laps, each with its name, so that no colour has to be known. */
function FlagLine({ race }: { race: RaceDetail }) {
  const share = (laps: number) => `${(laps / race.laps) * 100}%`;
  const step = race.laps > 50 ? 10 : 5;
  const ticks = [
    1,
    ...Array.from(
      { length: Math.floor((race.laps - 1) / step) },
      (_, i) => (i + 1) * step,
    ),
  ];
  return (
    <div aria-hidden="true" className="pt-7 pb-6">
      <div className="relative h-9 bg-rail">
        {race.periods.map((p) => (
          <span
            key={`${p.status}${p.lap_start}-${p.lap_end}`}
            className={`absolute bottom-0 ${p.status === "yellow" ? "h-3" : "h-full"}`}
            style={{
              left: share(p.lap_start - 1),
              width: share(p.lap_end - p.lap_start + 1),
              background: STATUS[p.status].colour,
            }}
          >
            {p.status !== "yellow" && (
              <span className="absolute bottom-full left-0 pb-1 text-xs font-bold whitespace-nowrap">
                {SHORT[p.status]}
              </span>
            )}
          </span>
        ))}
        {ticks.map((lap) => (
          <span
            key={lap}
            className="absolute top-full border-l border-edge pt-1 pl-1 text-xs text-mist"
            style={{ left: share(lap - 1) }}
          >
            {lap}
          </span>
        ))}
      </div>
    </div>
  );
}

const SHORT = { sc: "SC", vsc: "VSC", red: "RED", yellow: "", green: "" };

function Classification({ race }: { race: RaceDetail }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] border-separate border-spacing-y-0.5">
        <thead className="text-left text-sm text-mist">
          <tr>
            {["Finish", "Driver", "Grid", "Gained", "Points"].map((h, i) => (
              <th
                key={h}
                className={`px-2 py-1 font-normal ${i > 1 ? "text-right" : ""}`}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {race.drivers.map((d) => {
            const gained = d.grid && d.finish ? d.grid - d.finish : null;
            return (
              <tr key={d.code} className="bg-wall">
                <td
                  className="w-24 border-l-4 px-2"
                  style={{ borderColor: teamColour(d) }}
                >
                  <span
                    className={
                      d.status === "finished" ? "title text-3xl" : "text-sm"
                    }
                  >
                    {d.status === "finished" ? d.finish : finishText(d)}
                  </span>
                </td>
                <td className="py-1">
                  <span className="flex items-center gap-3">
                    <Portrait driver={d} size={40} />
                    <span className="leading-tight">
                      <span className="block font-bold">{d.name}</span>
                      <span className="block text-sm text-mist">{d.team}</span>
                    </span>
                  </span>
                </td>
                <td className="px-2 text-right">{d.grid ?? "pit lane"}</td>
                <td className="px-2 text-right">
                  {gained !== null && (
                    <span className={gained > 0 ? "font-bold" : "text-mist"}>
                      <span aria-hidden="true">
                        {gained > 0 ? "▲ " : gained < 0 ? "▼ " : ""}
                      </span>
                      {signed(gained, 0)}
                    </span>
                  )}
                </td>
                <td className="px-2 text-right font-bold">{d.points || ""}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Fact({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt className="text-sm text-mist">{name}</dt>
      <dd className="text-lg font-bold">{value}</dd>
    </div>
  );
}
