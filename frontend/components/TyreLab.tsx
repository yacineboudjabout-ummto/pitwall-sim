"use client";

import dynamic from "next/dynamic";
import { useMemo, useRef, useState } from "react";
import { api, type Tyres } from "@/lib/api";
import { COMPOUNDS, percent } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { useOnScreen, useStill, useWebgl } from "@/lib/motion";
import { THEME } from "@/lib/theme";
import { lossAt } from "@/lib/tyre";
import { Plot } from "./Plot";
import type { ViewProps } from "./RacePage";
import { Stage } from "./track/Stage";
import { TyreDrawing } from "./tyres/TyreDrawing";
import { Panel, Trouble, Tyre, Working } from "./ui";

const TyreScene = dynamic(() => import("./tyres/TyreScene"), { ssr: false });

export function TyreLab({ race }: ViewProps) {
  const id = race.summary.race_id;
  const tyres = useLoad(id, () => api.tyres(id));
  if (tyres.state === "loading") return <Working what="Drawing the curves" />;
  if (tyres.state === "error")
    return <Trouble problem={tyres.problem} retry={tyres.retry} />;
  const t = tyres.data;
  return (
    <div className="flex flex-col gap-8">
      <Panel
        title="Tyre wear"
        note={`Line and band: what the engine expected before this race, from ${t.earlier_races} earlier dry races, ${t.earlier_here} of them here. The band holds 80% of its guesses. Dots: laps really driven, which it had not seen.`}
      >
        <Wear curves={t.curves} />
        <p className="max-w-prose text-sm text-mist">
          Dots line up with the curve by each driver’s average, so compare the
          slope and not the height. Tyres are changed before they fail, so
          guesses beyond the oldest tyre seen are wider on purpose.
        </p>
      </Panel>
      <Panel title="Stops and neutralisations here">
        <dl className="grid max-w-4xl grid-cols-2 gap-4 sm:grid-cols-3">
          {[
            ["A stop costs", `${t.pit_loss_s.toFixed(1)} s`],
            [
              "Under a Safety Car",
              t.pit_loss_sc_s ? `${t.pit_loss_sc_s.toFixed(1)} s` : "unknown",
            ],
            [
              "Under a VSC",
              t.pit_loss_vsc_s ? `${t.pit_loss_vsc_s.toFixed(1)} s` : "unknown",
            ],
            ["Chance of a Safety Car", percent(t.chance_sc)],
            ["Chance of a VSC", percent(t.chance_vsc)],
            ["Chance of a red flag", percent(t.chance_red)],
          ].map(([name, value]) => (
            <div key={name}>
              <dt className="text-sm text-mist">{name}</dt>
              <dd className="text-xl font-bold">{value}</dd>
            </div>
          ))}
        </dl>
      </Panel>
    </div>
  );
}

/** One slider ages all three tyres. The tyres, the numbers and the charts read the same curve. */
function Wear({ curves }: { curves: Tyres["curves"] }) {
  const oldest = Math.max(...curves.map((c) => c.curve.at(-1)!.age));
  const [age, setAge] = useState(Math.round(oldest / 3));
  const box = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  const [webgl, still, seen] = [useWebgl(), useStill(), useOnScreen(box)];
  const now = curves.map((c) => ({
    colour: COMPOUNDS[c.compound].colour,
    ...lossAt(c, age),
  }));
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <label htmlFor="age" className="title text-4xl">
          {age} {age === 1 ? "lap" : "laps"} old
        </label>
        <input
          id="age"
          type="range"
          className="min-w-56 flex-1 accent-chalk"
          min={0}
          max={oldest}
          value={age}
          aria-valuetext={`${age} laps`}
          onChange={(e) => setAge(Number(e.target.value))}
        />
      </div>
      <div
        ref={box}
        data-testid="tyres"
        data-scene={ready ? "3d" : "drawing"}
        className="carbon relative h-40 sm:h-72"
      >
        <Stage
          ready={ready}
          drawing={
            <div className="grid size-full grid-cols-3 p-3">
              {now.map((t) => (
                <TyreDrawing key={t.colour} {...t} />
              ))}
            </div>
          }
          scene={
            webgl && (
              <TyreScene
                tyres={now}
                still={still}
                running={seen}
                onReady={() => setReady(true)}
              />
            )
          }
        />
      </div>
      <dl className="grid grid-cols-3 gap-3 text-center" aria-live="polite">
        {curves.map((c, i) => (
          <div key={c.compound} data-testid={`loss-${c.compound}`}>
            <dt className="text-sm text-mist">{COMPOUNDS[c.compound].name}</dt>
            <dd>
              <span className="title text-4xl text-call sm:text-5xl">
                {now[i]!.middle.toFixed(1)} s
              </span>
              <span className="block text-sm">
                slower a lap, {now[i]!.low.toFixed(1)} to{" "}
                {now[i]!.high.toFixed(1)}
              </span>
              {age > c.curve.at(-1)!.age && (
                <span className="block text-sm text-mist">
                  curve ends at {c.curve.at(-1)!.age} laps
                </span>
              )}
            </dd>
          </div>
        ))}
      </dl>
      <p className="max-w-prose text-sm text-mist">
        The tread thins as the engine’s own curve climbs. Its depth and its
        grain are drawn to be seen, and measure nothing.
      </p>
      <div className="grid gap-6 lg:grid-cols-3">
        {curves.map((c) => (
          <Curve key={c.compound} curve={c} age={age} />
        ))}
      </div>
    </div>
  );
}

function Curve({
  curve,
  age,
}: {
  curve: Tyres["curves"][number];
  age: number;
}) {
  const { colour, name } = COMPOUNDS[curve.compound];
  const data = useMemo(() => {
    const ages = curve.curve.map((p) => p.age);
    return [
      {
        x: curve.laps.map((p) => p.age),
        y: curve.laps.map((p) => p.loss),
        mode: "markers",
        marker: { color: colour, size: 4, opacity: 0.4 },
        hovertemplate: "%{x} laps old, %{y:.1f} s<extra></extra>",
      },
      {
        x: [...ages, ...ages.toReversed()],
        y: [
          ...curve.curve.map((p) => p.high),
          ...curve.curve.map((p) => p.low).toReversed(),
        ],
        fill: "toself",
        fillcolor: `${THEME.call}38`,
        line: { width: 0 },
        mode: "lines",
        hoverinfo: "skip",
      },
      {
        x: ages,
        y: curve.curve.map((p) => p.middle),
        mode: "lines",
        line: { color: THEME.call, width: 3 },
        hovertemplate: "Expected at %{x} laps: %{y:.2f} s<extra></extra>",
      },
    ];
  }, [curve, colour]);
  const last = curve.curve.at(-1)!;
  // The age on the slider, as a line through the chart.
  const layout = useMemo(
    () => ({
      yaxis: { range: [-1.5, 5] },
      shapes: [
        {
          type: "line",
          yref: "paper",
          x0: age,
          x1: age,
          y0: 0,
          y1: 1,
          line: { color: THEME.chalk, width: 1.5 },
        },
      ],
    }),
    [age],
  );
  return (
    <div>
      <h3 className="flex items-center gap-2 text-lg font-bold">
        <Tyre compound={curve.compound} />
        {name}
        <span className="font-normal text-mist">
          {curve.wear_s.toFixed(3)} s per lap
        </span>
      </h3>
      <Plot
        data={data}
        x="Tyre age, laps"
        y="Seconds lost"
        summary={`${name}: ${last.middle.toFixed(1)} seconds a lap slower after ${last.age} laps, between ${last.low.toFixed(1)} and ${last.high.toFixed(1)}`}
        layout={layout}
      />
      {!curve.laps.length && (
        <p className="text-sm text-mist">Not used in this race.</p>
      )}
    </div>
  );
}
