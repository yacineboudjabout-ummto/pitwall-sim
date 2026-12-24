"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  ApiError,
  type Advice,
  type FieldAdvice,
  type Outcome,
  type Problem,
  type Strategy,
} from "@/lib/api";
import { useAddress } from "@/lib/address";
import { plain, planText, signed } from "@/lib/format";
import { arrange, SORTS, saveChart, type Sort } from "@/lib/gantt";
import { useJob, type Loaded } from "@/lib/hooks";
import { AS_EXPECTED } from "@/lib/scenario";
import { Board } from "./Board";
import { Gantt } from "./Gantt";
import type { ViewProps } from "./RacePage";
import { Button, Field, inputLook, Trouble, Tyre, Working } from "./ui";

export function StrategyView({
  race,
  driver,
  field,
  ready,
  progress,
}: ViewProps & {
  ready: boolean;
  progress: Loaded<FieldAdvice> & { retry: () => void };
}) {
  const [params, set] = useAddress();
  const id = race.summary.race_id;
  const sort = (params.get("sort") ?? "finish") as Sort;
  const [filter, setFilter] = useState("");
  const [range, setRange] = useState<[number, number]>([1, race.laps]);
  const chart = useRef<SVGSVGElement>(null);
  const advice = useJob<Advice>(ready ? `${id}:${driver}` : null, () =>
    api.optimize(id, {
      driver,
      scenario: AS_EXPECTED,
      objective: "position",
      risk: 0,
    }),
  );
  const own = advice.state === "ready" ? advice.data : undefined;
  const [edit, setEdit] = useState<{ driver: string; plan: Strategy }>();
  const edited = edit?.driver === driver ? edit.plan : undefined;
  const moveStop = (stop: number, lap: number) => {
    const plan = edited ?? own?.plan.strategy;
    if (!plan) return;
    const stops = (plan.stops ?? []).map((s, i) =>
      i === stop ? { ...s, lap } : s,
    );
    // A plan the user moved stands as drawn: it no longer reacts to a Safety Car.
    setEdit({ driver, plan: { ...plan, stops, rules: [] } });
  };
  const drivers = useMemo(
    () => arrange(race, sort in SORTS ? sort : "finish", filter),
    [race, sort, filter],
  );
  const zoomed = range[0] !== 1 || range[1] !== race.laps;
  const span = range[1] - range[0] + 1;
  const pan = (by: number) => {
    const first = Math.min(race.laps - span + 1, Math.max(1, range[0] + by));
    setRange([first, first + span - 1]);
  };

  return (
    <div className="flex flex-col gap-5">
      {progress.state === "error" && (
        <Trouble problem={progress.problem} retry={progress.retry} />
      )}
      {own && (
        <Board
          advice={own}
          driver={race.drivers.find((d) => d.code === driver)!}
        />
      )}
      {ready && advice.state === "loading" && (
        <Working job={advice.job} what={`Searching for ${driver}`} />
      )}
      {advice.state === "error" && (
        <Trouble problem={advice.problem} retry={advice.retry} />
      )}
      {own &&
        // Always there, so that the chart does not jump away under a drag.
        (edited ? (
          <Edited
            race={id}
            driver={driver}
            plan={edited}
            advice={own}
            onReset={() => setEdit(undefined)}
          />
        ) : (
          <p className="flex min-h-15 items-center border-l-4 border-rail px-4 text-mist">
            Move a lilac handle on the chart to try a plan of your own.
          </p>
        ))}

      <div className="flex flex-wrap items-end gap-3">
        <Field label="Sort by">
          <select
            className={inputLook}
            value={sort}
            onChange={(e) => set({ sort: e.target.value })}
          >
            {Object.entries(SORTS).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Driver or team">
          <input
            type="search"
            className={inputLook}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </Field>
        <Button
          onClick={() => {
            const middle = (range[0] + range[1]) / 2;
            const half = Math.max(5, span / 4);
            setRange([
              Math.max(1, Math.round(middle - half)),
              Math.min(race.laps, Math.round(middle + half)),
            ]);
          }}
          disabled={span <= 10}
        >
          Zoom in
        </Button>
        {zoomed && (
          <>
            <Button onClick={() => pan(-Math.ceil(span / 2))}>Earlier</Button>
            <Button onClick={() => pan(Math.ceil(span / 2))}>Later</Button>
            <Button onClick={() => setRange([1, race.laps])}>Whole race</Button>
          </>
        )}
        <span className="grow" />
        {(["png", "svg"] as const).map((kind) => (
          <Button
            key={kind}
            onClick={() =>
              chart.current &&
              void saveChart(
                chart.current,
                `pit-wall-${id}`,
                kind,
                race.summary.is_synthetic
                  ? `${race.summary.name}, synthetic data`
                  : `${race.summary.name} ${race.summary.season}`,
              )
            }
          >
            Save {kind.toUpperCase()}
          </Button>
        ))}
      </div>

      {drivers.length ? (
        <Gantt
          race={race}
          drivers={drivers}
          field={field}
          advice={own}
          selected={driver}
          onSelect={(code) => set({ driver: code })}
          edited={edited}
          onMoveStop={moveStop}
          range={range}
          onRange={setRange}
          svgRef={chart}
        />
      ) : (
        <p className="py-8 text-mist">
          No driver or team matches “{filter}”. Clear the field to see everyone.
        </p>
      )}
      {ready && progress.state === "loading" && (
        <Working job={progress.job} what="Asking the engine about every car" />
      )}
      <Legend />
      {own && (
        <div className="grid gap-x-10 gap-y-6 lg:grid-cols-2">
          <section>
            <h2 className="title text-[1.75rem]">Why</h2>
            <ul className="mt-1 flex max-w-prose list-disc flex-col gap-1 pl-5">
              {own.reasons.map((r) => (
                <li key={r}>{plain(r)}</li>
              ))}
              {own.windows.map((w) => (
                <li key={w.stop}>
                  Stop {w.stop} can be made from lap {w.laps[0]} to{" "}
                  {w.laps.at(-1)} without a real loss.
                </li>
              ))}
            </ul>
          </section>
          <Alternatives advice={own} />
        </div>
      )}
    </div>
  );
}

function Alternatives({ advice }: { advice: Advice }) {
  return (
    <section>
      <h2 className="title text-[1.75rem]">Plans compared</h2>
      <table className="mt-1 w-full max-w-prose">
        <thead className="text-left text-sm text-mist">
          <tr>
            <th className="py-1 font-normal">Plan</th>
            <th className="py-1 text-right font-normal">Places behind</th>
            <th className="py-1 pl-4 font-normal">Verdict</th>
          </tr>
        </thead>
        <tbody>
          {advice.ranked.map((r, i) => (
            <tr key={r.plan.label} className="border-t border-rail">
              <td className="py-1.5">
                {planText(r.plan.strategy)}
                {!r.plan.strategy.rules?.length && ", ignores Safety Cars"}
              </td>
              <td className="py-1.5 text-right">
                {i ? r.behind.toFixed(2) : "best"}
              </td>
              <td className="py-1.5 pl-4">
                {i ? (r.too_close ? "Too close to call" : "Worse") : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Legend() {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-mist">
      <span className="flex flex-wrap items-center gap-2">
        <Tyre compound="SOFT" size={18} /> soft
        <Tyre compound="MEDIUM" size={18} /> medium
        <Tyre compound="HARD" size={18} /> hard
        <Tyre compound="INTERMEDIATE" size={18} /> intermediate
        <Tyre compound="WET" size={18} /> wet
      </span>
      <span>Thick bar: what the team did.</span>
      <span className="flex items-center gap-2">
        <span className="h-4 w-1 bg-call" />
        Thin bar: advised before the race.
      </span>
      <span>
        Drag a lilac handle, or use the arrow keys on it, to move a stop. Drag
        over the top of the chart to zoom.
      </span>
    </div>
  );
}

/** What happens to the race when the user moves a stop. */
function Edited({
  race,
  driver,
  plan,
  advice,
  onReset,
}: {
  race: string;
  driver: string;
  plan: Strategy;
  advice: Advice;
  onReset: () => void;
}) {
  const [found, setFound] = useState<{ key: string; outcome: Outcome }>();
  const [problem, setProblem] = useState<{ key: string; value: Problem }>();
  const key = JSON.stringify(plan);
  useEffect(() => {
    const abort = new AbortController();
    // Wait for the hand to rest, so that a drag does not flood the server.
    const timer = setTimeout(() => {
      const body = { driver, strategy: plan, simulations: 4000 };
      api.simulate(race, body, abort.signal).then(
        (outcome) => setFound({ key, outcome }),
        (error: unknown) => {
          if (abort.signal.aborted) return;
          if (error instanceof ApiError)
            setProblem({ key, value: error.problem });
        },
      );
    }, 180);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [race, driver, key, plan]);
  const fresh = found?.key === key;
  const change = found
    ? found.outcome.position.value - advice.outcome.position.value
    : 0;
  return (
    <div
      role="status"
      data-testid="edited"
      className="flex flex-wrap items-center gap-x-6 gap-y-2 min-h-15 border-l-4 border-call bg-wall px-4 py-2"
    >
      <p>
        <strong>Your plan:</strong> {planText(plan)}
      </p>
      {problem?.key === key ? (
        <p className="text-alarm">
          {problem.value.error} {problem.value.next_step}
        </p>
      ) : found ? (
        <p className={fresh ? "" : "opacity-60"}>
          average place {found.outcome.position.value.toFixed(1)},{" "}
          {Math.abs(change) < 0.1
            ? "as good as the advice"
            : `${signed(change)} places against the advice`}
        </p>
      ) : (
        <p>Simulating</p>
      )}
      <Button onClick={onReset}>Back to the advice</Button>
    </div>
  );
}
