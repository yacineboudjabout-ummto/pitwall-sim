"use client";

import { api, type Backtest } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { signed } from "@/lib/format";
import { Panel, Trouble, Working } from "@/components/ui";

const STEPS = [
  [
    "Learn from earlier races",
    "Tyre wear, pit stops, Safety Cars and overtaking are fitted on races that were over before this one started. The code refuses later data.",
  ],
  [
    "Simulate the race",
    "Every car, lap by lap, thousands of times. Tyre wear, pace, Safety Cars, slow stops and retirements change each time.",
  ],
  [
    "Compare plans on the same luck",
    "Every plan meets the same Safety Cars and the same slow stops, so a difference comes from the plan.",
  ],
  [
    "Say when it does not matter",
    "If two plans are within a tenth of a place, the engine calls it too close.",
  ],
];

const LIMITS = [
  "A strategy that was not driven can never be checked. “Better than the team’s plan” is a statement inside this simulator.",
  "Teams know their fuel load, tyre temperatures and damage. The engine does not.",
  "It has at most two earlier visits to a circuit for a 2025 race, and does not know when a track was resurfaced.",
  "Rain is not simulated. Every car finishes on the lead lap.",
];

export default function Method() {
  const backtest = useLoad("backtest", api.backtest);
  return (
    <div className="flex max-w-5xl flex-col gap-12 pt-8">
      <h1 className="title max-w-4xl text-[clamp(3rem,7vw,6.5rem)] text-balance">
        As good as the teams, not better
      </h1>
      {backtest.state === "loading" && <Working what="Loading the results" />}
      {backtest.state === "error" && <Trouble problem={backtest.problem} />}
      {backtest.state === "ready" && <Results data={backtest.data} />}
      <Panel title="How it works">
        <ol className="grid gap-x-10 gap-y-5 sm:grid-cols-2">
          {STEPS.map(([title, text], i) => (
            <li key={title} className="flex gap-4">
              <span aria-hidden="true" className="title w-9 text-5xl text-edge">
                {i + 1}
              </span>
              <span>
                <strong className="block">{title}</strong>
                <span className="text-mist">{text}</span>
              </span>
            </li>
          ))}
        </ol>
      </Panel>
      <Panel title="What it cannot do">
        <ul className="flex max-w-prose list-disc flex-col gap-2 pl-5">
          {LIMITS.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function Results({ data }: { data: Backtest }) {
  const races = data.coverage.reduce((sum, c) => sum + c.races, 0);
  const words: Record<string, string> = {
    better: "Better",
    worse: "Worse",
    "no clear difference": "No clear difference",
  };
  return (
    <>
      <Panel
        title="Its plans against others"
        note={`${races} real races, each predicted from earlier ones only. Plans are judged with the tyre wear and Safety Cars that really happened. Negative is better.`}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem]">
            <thead className="text-left text-sm text-mist">
              <tr>
                <th className="py-1 pr-4 font-normal">Seasons</th>
                <th className="py-1 pr-4 font-normal">Against</th>
                <th className="py-1 pr-4 text-right font-normal">Places</th>
                <th className="py-1 pr-4 text-right font-normal">
                  Race time, s
                </th>
                <th className="py-1 font-normal">Verdict on places</th>
              </tr>
            </thead>
            <tbody>
              {data.strategy.map((r) => (
                <tr key={r.group + r.rival} className="border-t border-rail">
                  <td className="py-1.5 pr-4">{r.group}</td>
                  <td className="py-1.5 pr-4">{r.rival}</td>
                  <td className="py-1.5 pr-4 text-right">
                    {signed(r.places.value, 2)} ± {r.places.se.toFixed(2)}
                  </td>
                  <td className="py-1.5 pr-4 text-right">
                    {signed(r.time_s.value)} ± {r.time_s.se.toFixed(1)}
                  </td>
                  <td className="py-1.5 font-bold">
                    {words[r.places_verdict] ?? r.places_verdict}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel
        title="Does it know how unsure it is?"
        note="Real finishing places should fall inside the 80% interval 80% of the time. Correlation says whether it can tell which races are hard on tyres: 0 is guessing, 1 is perfect."
      >
        <div className="overflow-x-auto">
          <table className="w-full max-w-3xl min-w-[30rem]">
            <thead className="text-left text-sm text-mist">
              <tr>
                <th className="py-1 pr-4 font-normal">Seasons</th>
                <th className="py-1 pr-4 text-right font-normal">Inside 80%</th>
                <th className="py-1 pr-4 text-right font-normal">Inside 95%</th>
                <th className="py-1 text-right font-normal">
                  Tyre wear correlation
                </th>
              </tr>
            </thead>
            <tbody>
              {data.coverage.map((c) => (
                <tr key={c.group} className="border-t border-rail">
                  <td className="py-1.5 pr-4">{c.group}</td>
                  <td className="py-1.5 pr-4 text-right">
                    {Math.round(c.level_80.value * 100)}%
                  </td>
                  <td className="py-1.5 pr-4 text-right">
                    {Math.round(c.level_95.value * 100)}%
                  </td>
                  <td className="py-1.5 text-right">
                    {signed(c.wear_correlation.value, 2)} ±{" "}
                    {c.wear_correlation.se.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}
