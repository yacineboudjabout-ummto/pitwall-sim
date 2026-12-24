"use client";

import { useMemo, useState } from "react";
import { api, type Compound, type RaceDetail } from "@/lib/api";
import { useAddress } from "@/lib/address";
import { COMPOUNDS, percent } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { THEME } from "@/lib/theme";
import { Plot } from "./Plot";
import type { ViewProps } from "./RacePage";
import { Duel } from "./undercut/Duel";
import { Field, inputLook, Panel, Trouble, Working } from "./ui";
import { NumberField } from "./WhatIf";

const DRY: Compound[] = ["SOFT", "MEDIUM", "HARD"];
const SHARE = { yaxis: { range: [0, 1], tickformat: ".0%" } };

/** Tyre of a car at the start of a lap. */
function tyre(race: RaceDetail, code: string, lap: number) {
  const s = race.stints.find(
    (s) => s.driver === code && s.lap_start <= lap && s.lap_end >= lap,
  );
  const dry = s && (DRY as string[]).includes(s.compound);
  return {
    compound: (dry ? s.compound : "MEDIUM") as Compound,
    age: s ? Math.min(60, s.age_at_start + lap - s.lap_start) : lap - 1,
  };
}

export function Undercut({ race, driver }: ViewProps) {
  const [params, set] = useAddress();
  const lap = Number(params.get("lap")) || Math.round(race.laps * 0.3);
  // The car ahead on that lap, unless the user picked another.
  const place = race.positions[driver]?.[lap - 1];
  const ahead = Object.keys(race.positions).find(
    (code) => race.positions[code]?.[lap - 1] === (place ?? 0) - 1,
  );
  const target =
    params.get("target") ??
    ahead ??
    race.drivers.find((d) => d.code !== driver)!.code;
  const mine = tyre(race, driver, lap);
  const theirs = tyre(race, target, lap);
  const [gap, setGap] = useState(1.5);
  const [advantage, setAdvantage] = useState(0);
  const [fresh, setFresh] = useState<Compound>(
    mine.compound === "HARD" ? "MEDIUM" : "HARD",
  );
  const body = {
    gap_s: gap,
    lap,
    ahead_compound: theirs.compound,
    ahead_age: theirs.age,
    behind_compound: mine.compound,
    behind_age: mine.age,
    new_compound: fresh,
    pace_advantage_s: advantage,
  };
  const id = race.summary.race_id;
  const found = useLoad(`${id}${JSON.stringify(body)}`, () =>
    api.undercut(id, body),
  );
  const data = useMemo(() => {
    const points = found.state === "ready" ? found.data.points : [];
    const laps = points.map((p) => p.lap);
    return [
      {
        x: laps,
        y: points.map((p) => p.chance_together),
        name: "Both stop on the same lap",
        mode: "lines+markers",
        line: { color: THEME.mist, width: 2, dash: "dot" },
        hovertemplate: "Same lap: %{y:.0%}<extra></extra>",
      },
      {
        x: laps,
        y: points.map((p) => p.chance),
        name: `${driver} stops a lap earlier`,
        mode: "lines+markers",
        line: { color: THEME.call, width: 3 },
        marker: { size: 8 },
        hovertemplate: "Stopping on lap %{x}: %{y:.0%}<extra></extra>",
      },
    ];
  }, [found, driver]);
  const best =
    found.state === "ready"
      ? found.data.points.reduce((a, b) => (b.chance > a.chance ? b : a))
      : undefined;

  return (
    <Panel
      title={`Can ${driver} undercut ${target}?`}
      note="Two cars alone on the track. The one behind stops a lap earlier and uses its fresh tyres to get ahead. No bonus is built in: any gain comes from tyre wear and traffic."
    >
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Car ahead">
          <select
            className={inputLook}
            value={target}
            onChange={(e) => set({ target: e.target.value })}
          >
            {race.drivers
              .filter((d) => d.code !== driver && d.status !== "dns")
              .map((d) => (
                <option key={d.code}>{d.code}</option>
              ))}
          </select>
        </Field>
        <NumberField
          label="Lap"
          value={lap}
          low={2}
          high={race.laps - 6}
          onChange={(value) => set({ lap: String(value), target: null })}
        />
        <NumberField
          label="Gap, s"
          value={gap}
          low={0}
          high={10}
          step={0.1}
          onChange={setGap}
        />
        <NumberField
          label={`${driver} faster by, s a lap`}
          value={advantage}
          low={-2}
          high={2}
          step={0.1}
          onChange={setAdvantage}
        />
        <Field label="New tyres">
          <select
            className={inputLook}
            value={fresh}
            onChange={(e) => setFresh(e.target.value as Compound)}
          >
            {DRY.map((c) => (
              <option key={c} value={c}>
                {COMPOUNDS[c].name}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <p className="text-mist">
        On lap {lap}, {driver} is on {mine.compound.toLowerCase()} tyres{" "}
        {mine.age} laps old, {target} on {theirs.compound.toLowerCase()} tyres{" "}
        {theirs.age} laps old.
      </p>
      {found.state === "error" && <Trouble problem={found.problem} />}
      {found.state === "loading" && <Working what="Simulating the duel" />}
      {best && (
        <>
          <p className="text-lg" data-testid="undercut">
            Best on lap {best.lap}: {driver} comes out ahead{" "}
            <strong className="text-call">{percent(best.chance)}</strong> of the
            time, against {percent(best.chance_together)} if both stop together.
          </p>
          <Duel
            // Told again from the start when the answer changes.
            key={`${driver}${target}${best.lap}${best.chance}`}
            behind={race.drivers.find((d) => d.code === driver)!}
            ahead={race.drivers.find((d) => d.code === target)!}
            lap={best.lap}
            gap={gap}
            chance={best.chance}
            together={best.chance_together}
            tyre={fresh}
          />
          <div className="max-w-4xl">
            <Plot
              data={data}
              x="Lap of the stop"
              y={`Chance that ${driver} is ahead`}
              summary={`Chance of a successful undercut per lap, best ${percent(best.chance)} on lap ${best.lap}`}
              layout={SHARE}
            />
          </div>
          <p className="flex flex-wrap gap-x-6 text-sm text-mist">
            <span className="flex items-center gap-2">
              <span className="h-1 w-6 bg-call" /> {driver} stops a lap earlier
            </span>
            <span className="flex items-center gap-2">
              <span className="w-6 border-t-2 border-dotted border-mist" /> both
              stop on the same lap
            </span>
          </p>
        </>
      )}
    </Panel>
  );
}
