"use client";

import { createContext, useContext, useState } from "react";
import { api, type Advice, type Compound } from "@/lib/api";
import { useAddress } from "@/lib/address";
import {
  COMPOUNDS,
  percent,
  plain,
  planBars,
  planText,
  signed,
} from "@/lib/format";
import { useJob, type Loaded } from "@/lib/hooks";
import {
  AS_EXPECTED,
  decode,
  describe,
  encode,
  MAX_SCENARIOS,
  type Scenario,
  type ScenarioEvent,
} from "@/lib/scenario";
import { Distribution } from "./Distribution";
import type { ViewProps } from "./RacePage";
import { Button, Field, inputLook, Panel, Trouble, Tyre, Working } from "./ui";

const Laps = createContext(60);
const useLaps = () => useContext(Laps);

type Result = Loaded<Advice> & { retry: () => void };

/** Up to four versions of the race, side by side. All of it lives in the address. */
export function WhatIf({ race, driver }: ViewProps) {
  const [params, set] = useAddress();
  const id = race.summary.race_id;
  const middle = Math.round(race.laps * 0.42);
  const sample = encode({
    ...AS_EXPECTED,
    events: [{ kind: "sc", lap: middle, laps: 4 }],
  });
  const texts = (params.get("s") ?? `base,${sample}`)
    .split(",")
    .slice(0, MAX_SCENARIOS);
  const [open, setOpen] = useState(1);
  const save = (next: string[]) => set({ s: next.join(",") });
  const change = (index: number, scenario: Scenario) =>
    save(texts.map((t, i) => (i === index ? encode(scenario) : t)));
  const run = (text: string | undefined) =>
    text === undefined ? null : `${id}:${driver}:${text}`;
  const ask = (text: string | undefined) => () =>
    api.optimize(id, {
      driver,
      scenario: decode(text ?? "base"),
      objective: "position",
      risk: 0,
    });
  // Always four, because hooks cannot run in a loop of changing length.
  const results: Result[] = [
    useJob<Advice>(run(texts[0]), ask(texts[0])),
    useJob<Advice>(run(texts[1]), ask(texts[1])),
    useJob<Advice>(run(texts[2]), ask(texts[2])),
    useJob<Advice>(run(texts[3]), ask(texts[3])),
  ];
  const done = results.flatMap((r) => (r.state === "ready" ? [r.data] : []));
  const peak = Math.max(0.2, ...done.flatMap((a) => a.outcome.positions));
  const first = results[0]?.state === "ready" ? results[0].data : undefined;
  const current = Math.min(open, texts.length - 1);

  return (
    <Laps.Provider value={race.laps}>
      <div className="flex flex-col gap-6">
        <Panel
          title={`What if, for ${driver}`}
          note="Each column is one version of the race. The engine answers an event only once it happens: everything before it stays as planned. Copy the address to share this page."
          aside={
            texts.length < MAX_SCENARIOS && (
              <Button
                onClick={() => {
                  save([...texts, "base"]);
                  setOpen(texts.length);
                }}
              >
                Add a scenario
              </Button>
            )
          }
        >
          <div
            className="grid gap-px overflow-hidden rounded bg-rail"
            style={{
              gridTemplateColumns: `repeat(auto-fit, minmax(min(15rem, 100%), 1fr))`,
            }}
          >
            {texts.map((text, i) => (
              <Column
                key={i}
                title={describe(decode(text))}
                result={results[i]!}
                peak={peak}
                against={i ? first : undefined}
                editing={i === current}
                onEdit={() => setOpen(i)}
                onRemove={
                  texts.length > 1
                    ? () => save(texts.filter((_, k) => k !== i))
                    : undefined
                }
              />
            ))}
          </div>
        </Panel>
        <Editor
          key={current}
          name={describe(decode(texts[current]!))}
          scenario={decode(texts[current]!)}
          laps={race.laps}
          cars={race.drivers.filter((d) => d.status !== "dns").length}
          onChange={(s) => change(current, s)}
        />
        <p className="max-w-prose text-sm text-mist">
          Rain is not simulated, so there is no rain scenario.
        </p>
      </div>
    </Laps.Provider>
  );
}

function Column({
  title,
  result,
  peak,
  against,
  editing,
  onEdit,
  onRemove,
}: {
  title: string;
  result: Result;
  peak: number;
  against?: Advice;
  editing: boolean;
  onEdit: () => void;
  onRemove?: () => void;
}) {
  const now = result.state === "ready" ? result.data : undefined;
  // This answer and the one before it, so that the difference can be drawn.
  const [kept, setKept] = useState<{ last?: Advice; earlier?: Advice }>({});
  if (now && now !== kept.last) setKept({ last: now, earlier: kept.last });
  const answer = now ?? kept.last;
  const earlier =
    kept.earlier?.driver === answer?.driver ? kept.earlier : undefined;
  return (
    <article
      data-testid="scenario"
      className={`flex flex-col gap-3 px-4 py-4 ${editing ? "bg-wall" : "bg-tarmac"}`}
    >
      <h3 className="min-h-12 text-lg leading-tight font-bold">{title}</h3>
      {result.state === "loading" && (
        <Working job={result.job} what="Waiting for the engine" />
      )}
      {result.state === "error" && (
        <Trouble problem={result.problem} retry={result.retry} />
      )}
      {/* The last answer stays, dimmed, until the new one moves into its place. */}
      {result.state !== "error" && answer && (
        <div
          className={`flex flex-col gap-3 transition-opacity duration-(--quick) ${result.state === "loading" ? "opacity-35" : ""}`}
          aria-hidden={result.state === "loading"}
          inert={result.state === "loading"}
        >
          <Answer
            advice={answer}
            peak={peak}
            against={against}
            earlier={earlier}
          />
        </div>
      )}
      <div className="mt-auto flex gap-2 pt-1">
        <Button onClick={onEdit} pressed={editing}>
          {editing ? "Editing below" : "Edit"}
        </Button>
        {onRemove && (
          <Button onClick={onRemove} label={`Remove ${title}`}>
            Remove
          </Button>
        )}
      </div>
    </article>
  );
}

function Answer({
  advice,
  peak,
  against,
  earlier,
}: {
  advice: Advice;
  peak: number;
  against?: Advice;
  earlier?: Advice;
}) {
  const { outcome, plan, before } = advice;
  const change = against
    ? outcome.position.value - against.outcome.position.value
    : 0;
  const stops = plan.strategy.stops ?? [];
  return (
    <>
      <p
        data-testid="answer"
        className="title flex flex-wrap items-center gap-2.5 text-6xl text-call"
      >
        <Tyre compound={plan.strategy.start} size={34} />
        {stops.map((s) => (
          <span key={s.lap} className="flex items-center gap-2.5">
            {s.lap}
            <Tyre compound={s.compound} size={34} />
          </span>
        ))}
        {!stops.length && "no stop"}
      </p>
      <p className="min-h-5 text-sm text-mist">
        {before
          ? `Planned before: ${planText(before.strategy)}`
          : "From the start"}
      </p>
      <Timeline advice={advice} earlier={earlier} />
      <Distribution
        outcome={outcome}
        ghost={earlier?.outcome}
        peak={peak}
        label="Chance of each finishing place"
      />
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
        {[
          [
            "Average place",
            outcome.position.value.toFixed(1) +
              (against ? ` (${signed(change)})` : ""),
          ],
          [
            "80% of races",
            `P${outcome.position_p10} to P${outcome.position_p90}`,
          ],
          ["Podium", percent(outcome.podium.value)],
          ["Points", percent(outcome.in_points.value)],
        ].map(([name, value]) => (
          <div key={name}>
            <dt className="text-sm text-mist">{name}</dt>
            <dd className="font-bold">{value}</dd>
          </div>
        ))}
      </dl>
      {earlier && (
        <p className="text-sm text-mist">
          White lines: the answer before your last change,{" "}
          {planText(earlier.plan.strategy)}.
        </p>
      )}
      <p className="text-sm">
        {before && `${advice.reasons[0]} `}
        {advice.too_close
          ? "Too close to call: other plans are as good."
          : plain(advice.reasons.at(before ? 1 : 0) ?? "")}
      </p>
    </>
  );
}

/** The plan along the race. Stops slide when the plan changes. */
function Timeline({ advice, earlier }: { advice: Advice; earlier?: Advice }) {
  const laps = useLaps();
  const bars = planBars(advice.plan.strategy, laps);
  const old = earlier?.plan.strategy.stops ?? [];
  return (
    <div className="relative h-5" aria-hidden="true">
      {bars.map((b, i) => (
        <span
          key={i}
          className="absolute inset-y-0 border-l-2 border-tarmac transition-[left,width] duration-(--scene) ease-move"
          style={{
            left: `${((b.from - 1) / laps) * 100}%`,
            width: `${((b.to - b.from + 1) / laps) * 100}%`,
            background: COMPOUNDS[b.compound].colour,
          }}
        />
      ))}
      {old.map((s) => (
        <span
          key={s.lap}
          className="absolute -inset-y-1 w-0.5 bg-chalk"
          style={{ left: `${(s.lap / laps) * 100}%` }}
        />
      ))}
    </div>
  );
}

const KINDS = { sc: "Safety Car", vsc: "Virtual Safety Car", red: "Red flag" };

function Editor({
  name,
  scenario,
  laps,
  cars,
  onChange,
}: {
  name: string;
  scenario: Scenario;
  laps: number;
  cars: number;
  onChange: (scenario: Scenario) => void;
}) {
  const event = (index: number, changes: Partial<ScenarioEvent>) =>
    onChange({
      ...scenario,
      events: scenario.events.map((e, i) =>
        i === index ? { ...e, ...changes } : e,
      ),
    });
  return (
    <Panel title="Change this scenario" note={name}>
      <div className="flex flex-col gap-4">
        {scenario.events.map((e, i) => (
          <fieldset key={i} className="flex flex-wrap items-end gap-3">
            <legend className="sr-only">Event {i + 1}</legend>
            <Field label="Event">
              <select
                className={inputLook}
                value={e.kind}
                onChange={(x) =>
                  event(i, { kind: x.target.value as ScenarioEvent["kind"] })
                }
              >
                {Object.entries(KINDS).map(([key, text]) => (
                  <option key={key} value={key}>
                    {text}
                  </option>
                ))}
              </select>
            </Field>
            <NumberField
              label="From lap"
              value={e.lap}
              low={2}
              high={laps - 2}
              onChange={(lap) => event(i, { lap })}
            />
            {e.kind !== "red" && (
              <NumberField
                label="For laps"
                value={e.laps}
                low={1}
                high={15}
                onChange={(n) => event(i, { laps: n })}
              />
            )}
            <Button
              onClick={() =>
                onChange({
                  ...scenario,
                  events: scenario.events.filter((_, k) => k !== i),
                })
              }
            >
              Remove event
            </Button>
          </fieldset>
        ))}
        <div className="flex flex-wrap items-end gap-3">
          {scenario.events.length < 4 && (
            <Button
              kind="main"
              onClick={() =>
                onChange({
                  ...scenario,
                  events: [
                    ...scenario.events,
                    { kind: "sc", lap: Math.round(laps / 2), laps: 4 },
                  ],
                })
              }
            >
              Add an event
            </Button>
          )}
          <NumberField
            label="Tyre wear, 1 is normal"
            value={scenario.wear}
            low={0}
            high={3}
            step={0.1}
            onChange={(wear) => onChange({ ...scenario, wear })}
          />
          <NumberField
            label="Time penalty, s"
            value={scenario.penalty_s}
            low={0}
            high={60}
            step={5}
            onChange={(penalty_s) => onChange({ ...scenario, penalty_s })}
          />
          <NumberField
            label="First stop slower by, s"
            value={scenario.slow_stop_s}
            low={0}
            high={60}
            onChange={(slow_stop_s) => onChange({ ...scenario, slow_stop_s })}
          />
          <Field label="Starting tyre">
            <select
              className={inputLook}
              value={scenario.start ?? ""}
              onChange={(x) =>
                onChange({
                  ...scenario,
                  start: (x.target.value || null) as Compound | null,
                })
              }
            >
              <option value="">Engine decides</option>
              <option value="SOFT">Soft</option>
              <option value="MEDIUM">Medium</option>
              <option value="HARD">Hard</option>
            </select>
          </Field>
          <Field label="Grid slot">
            <select
              className={inputLook}
              value={scenario.grid ?? ""}
              onChange={(x) =>
                onChange({ ...scenario, grid: Number(x.target.value) || null })
              }
            >
              <option value="">As it was</option>
              {Array.from({ length: cars }, (_, i) => (
                <option key={i} value={i + 1}>
                  P{i + 1}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </div>
    </Panel>
  );
}

/** Applies a number once the user has finished typing it, kept within its limits. */
export function NumberField({
  label,
  value,
  low,
  high,
  step = 1,
  onChange,
}: {
  label: string;
  value: number;
  low: number;
  high: number;
  step?: number;
  onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState<string>();
  const apply = (text: string) => {
    const wanted = Number(text);
    setDraft(undefined);
    if (text.trim() === "" || !Number.isFinite(wanted)) return;
    const kept = Math.min(high, Math.max(low, wanted));
    if (kept !== value) onChange(kept);
  };
  return (
    <Field label={label}>
      <input
        type="number"
        className={`${inputLook} w-28`}
        min={low}
        max={high}
        step={step}
        value={draft ?? value}
        onChange={(e) => {
          // The small arrows and arrow keys change the value for good, typing does not.
          const native = e.nativeEvent as InputEvent;
          if (native.inputType) setDraft(e.target.value);
          else apply(e.target.value);
        }}
        onBlur={(e) => draft !== undefined && apply(e.target.value)}
        onKeyDown={(e) =>
          e.key === "Enter" && apply((e.target as HTMLInputElement).value)
        }
      />
    </Field>
  );
}
