"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type RaceDetail, type Timing, type Track } from "@/lib/api";
import { useAddress } from "@/lib/address";
import { useLoad } from "@/lib/hooks";
import { useOnScreen, useStill, useWebgl } from "@/lib/motion";
import { FLAGS, ON_TYRE, teamColour } from "@/lib/theme";
import { clockwork, lapIndex, raceClock, standings } from "@/lib/timing";
import { shapeOf } from "@/lib/track";
import { EngineCall } from "./replay/EngineCall";
import { FlatMap } from "./replay/FlatMap";
import type { View } from "./replay/ReplayScene";
import { Tower, type TowerRow } from "./replay/Tower";
import { useRaceClock } from "./replay/useRaceClock";
import type { ViewProps } from "./RacePage";
import { Stage } from "./track/Stage";
import { useTurn } from "./track/useTurn";
import { Button, Trouble, Working } from "./ui";

const ReplayScene = dynamic(() => import("./replay/ReplayScene"), {
  ssr: false,
});
/** With reduced motion, playing goes from lap to lap at this pace. */
const STEP_MS = 1600;
const SPEEDS = [1, 10, 30, 60];
const VIEWS: Record<View, string> = {
  orbit: "Circuit",
  follow: "Follow",
  top: "From above",
};
const PERIODS = {
  yellow: "Yellow flag",
  sc: "Safety Car",
  vsc: "Virtual Safety Car",
  red: "Red flag",
} as const;

export function Replay(props: ViewProps) {
  const { summary } = props.race;
  const timing = useLoad(`timing${summary.race_id}`, () =>
    api.timing(summary.race_id),
  );
  const track = useLoad(summary.has_track ? summary.race_id : null, () =>
    api.track(summary.race_id),
  );
  if (timing.state === "error")
    return <Trouble problem={timing.problem} retry={timing.retry} />;
  if (track.state === "error")
    return <Trouble problem={track.problem} retry={track.retry} />;
  if (
    timing.state === "loading" ||
    (summary.has_track && track.state === "loading")
  )
    return <Working what="Loading the lap times" />;
  return (
    <Player
      {...props}
      timing={timing.data}
      track={track.state === "ready" ? track.data : undefined}
    />
  );
}

const tyreOn = (race: RaceDetail, code: string, lap: number) =>
  race.stints.find(
    (s) => s.driver === code && s.lap_start <= lap && s.lap_end >= lap,
  )?.compound;

/** Without a stored shape, cars go round at an even pace and only the tower is shown. */
const EVEN = Array.from({ length: 100 }, (_, i) => i / 100);

function Player({
  race,
  driver,
  timing,
  track,
}: ViewProps & { timing: Timing; track?: Track }) {
  const [params, set] = useAddress();
  const id = race.summary.race_id;
  const work = useMemo(
    () =>
      clockwork(
        timing,
        race.drivers,
        track?.time ?? EVEN,
        track?.length_m ?? 5000,
      ),
    [timing, race, track],
  );
  const shape = useMemo(() => track && shapeOf(track), [track]);
  const colours = useMemo(
    () => new Map(race.drivers.map((d) => [d.code, teamColour(d)])),
    [race],
  );

  // Laps are counted on the chosen car, or on the winner once that car is out.
  const longest = work.cars.reduce((a, b) =>
    b.marks.length > a.marks.length ? b : a,
  );
  const own = work.cars.find((c) => c.code === driver);
  const startOf = (lap: number) => {
    const marks = own && lap < own.marks.length ? own.marks : longest.marks;
    return marks[Math.min(lap, marks.length) - 1]! + 0.02;
  };
  const lapAt = (now: number) => {
    const marks = own && now < own.marks.at(-1)! ? own.marks : longest.marks;
    return Math.min(race.laps, lapIndex(marks, now) + 1);
  };
  const [first] = useState(() => {
    const wanted = Math.round(Number(params.get("at"))) || 1;
    return startOf(Math.min(race.laps, Math.max(1, wanted)));
  });

  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(30);
  const [view, setView] = useState<View>("orbit");
  const [lap, setLap] = useState(() => lapAt(first));
  const [webgl, still] = [useWebgl(), useStill()];

  // The engine is asked at the start of a lap. The next lap waits for its answer.
  const running = lap >= 2 && race.positions[driver]?.[lap - 2] != null;
  const asked = running && lap < race.laps;
  const call = useLoad(asked ? `${id}:${driver}:${lap}` : null, () =>
    api.call(id, driver, lap),
  );
  const thinking = asked && call.state === "loading";
  const limit = thinking ? startOf(lap + 1) - 0.04 : work.duration + 2;
  const { clockRef, shown, seek } = useRaceClock(first, {
    playing: playing && !still,
    speed,
    limit,
  });
  const over = shown >= work.duration;
  const waiting = playing && thinking && !still && shown >= limit - 0.01;

  const now = lapAt(shown);
  if (now !== lap) setLap(now);
  useEffect(() => {
    if (params.get("at") !== String(lap) && lap > 1) set({ at: String(lap) });
  }, [lap, params, set]);
  const go = (to: number) => {
    const next = Math.min(race.laps, Math.max(1, to));
    seek(startOf(next));
    set({ at: String(next) });
  };
  const goRef = useRef(go);
  useEffect(() => {
    goRef.current = go;
  });
  useEffect(() => {
    if (!playing || !still || thinking || lap >= race.laps) return;
    const timer = setTimeout(() => goRef.current(lap + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, still, thinking, lap, race.laps]);

  const rows = useMemo<TowerRow[]>(
    () => [
      ...standings(work, shown).map((r) => ({
        ...r,
        colour: colours.get(r.code)!,
        compound: tyreOn(race, r.code, Math.max(1, r.place.lap)),
      })),
      // Cars that never completed a lap have no times.
      ...race.drivers
        .filter(
          (d) =>
            d.status !== "dns" && !work.cars.some((c) => c.code === d.code),
        )
        .map((d) => ({
          code: d.code,
          colour: colours.get(d.code)!,
          out: true,
          gap: null,
          lapsDown: 0,
          place: {
            progress: 0,
            spot: 0,
            lap: 1,
            inPit: false,
            state: "done" as const,
          },
        })),
    ],
    [work, shown, colours, race],
  );
  const period = timing.periods
    .filter((p) => p.starts_s <= shown && p.ends_s > shown)
    .sort((a, b) => WEIGHT[b.status] - WEIGHT[a.status])[0];

  const box = useRef<HTMLDivElement>(null);
  const seen = useOnScreen(box);
  const { yawRef, turned, handle } = useTurn(0.5);
  const [ready, setReady] = useState(false);

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
        <div>
          <h2 className="title text-5xl">
            Lap {lap} of {race.laps}
          </h2>
          <p className="pt-1 text-mist">
            Race time {raceClock(shown)}
            {waiting ? ". Waiting for the engine's call" : ""}
          </p>
        </div>
        {period && period.status !== "green" && (
          <p
            role="status"
            data-testid="flag"
            className="slab title px-6 py-2 text-2xl"
            style={
              {
                "--slab": FLAGS[period.status],
                color: ON_TYRE,
              } as React.CSSProperties
            }
          >
            {PERIODS[period.status]}
          </p>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)] xl:grid-cols-[15rem_minmax(0,1fr)_19rem]">
        <div className="order-3 lg:order-none lg:row-span-2 xl:row-span-1">
          <Tower
            rows={rows}
            selected={driver}
            onSelect={(code) => set({ driver: code })}
          />
        </div>
        <div className="flex min-w-0 flex-col gap-3">
          {shape ? (
            <div
              ref={box}
              {...handle}
              aria-label={`${race.summary.circuit_name}, lap ${lap}. ${rows[0]?.code} leads. Turn it with the arrow keys. The order is in the list`}
              data-testid="replay"
              data-scene={ready ? "3d" : "drawing"}
              data-clock={shown.toFixed(1)}
              className="carbon relative h-80 cursor-grab touch-pan-y overflow-hidden active:cursor-grabbing sm:h-[26rem] lg:h-[31rem]"
            >
              <Stage
                ready={ready}
                drawing={
                  <FlatMap
                    shape={shape}
                    selected={driver}
                    cars={rows.map((r) => ({
                      ...r,
                      out: r.place.state === "done",
                    }))}
                  />
                }
                scene={
                  webgl && (
                    <ReplayScene
                      shape={shape}
                      work={work}
                      clockRef={clockRef}
                      colours={colours}
                      selected={driver}
                      view={view}
                      yawRef={yawRef}
                      stamp={`${shown}:${turned}`}
                      still={still}
                      running={seen}
                      onReady={() => setReady(true)}
                    />
                  )
                }
              />
            </div>
          ) : (
            <p className="bg-wall p-4 text-mist">
              The shape of this circuit is not stored. Download it from the
              first page to see the cars. The order and the engine’s calls work
              without it.
            </p>
          )}
          <input
            type="range"
            aria-label="Lap"
            className="w-full accent-chalk"
            min={1}
            max={race.laps}
            value={lap}
            onChange={(e) => go(Number(e.target.value))}
          />
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
            <div className="flex gap-2">
              <Button onClick={() => go(lap - 1)} disabled={lap <= 1}>
                Back
              </Button>
              <Button
                kind="main"
                onClick={() => {
                  if (over) go(1);
                  setPlaying(!playing || over);
                }}
              >
                {playing && !over ? "Pause" : over ? "Play again" : "Play"}
              </Button>
              <Button onClick={() => go(lap + 1)} disabled={lap >= race.laps}>
                Next
              </Button>
            </div>
            {!still && (
              <div role="group" aria-label="Speed" className="flex gap-1">
                {SPEEDS.map((s) => (
                  <Button
                    key={s}
                    pressed={speed === s}
                    onClick={() => setSpeed(s)}
                  >
                    {s}×
                  </Button>
                ))}
              </div>
            )}
            {shape && ready && (
              <div role="group" aria-label="Camera" className="flex gap-1">
                {Object.entries(VIEWS).map(([key, name]) => (
                  <Button
                    key={key}
                    pressed={view === key}
                    onClick={() => setView(key as View)}
                  >
                    {name}
                  </Button>
                ))}
              </div>
            )}
          </div>
          <p className="max-w-prose text-sm text-mist">
            Measured: when each car crosses the line. Between two crossings its
            place is estimated from the speeds of one real lap. Gaps are those
            at the last crossing. Cars are drawn far larger than life, and
            penalties added after the race are not shown.
            {track?.is_synthetic
              ? " The circuit and the race are invented."
              : ""}
          </p>
        </div>
        <div className="lg:col-start-2 xl:col-start-3">
          <EngineCall
            driver={driver}
            lap={lap}
            laps={race.laps}
            out={
              rows.find((r) => r.code === driver)?.out ??
              !race.positions[driver]?.[0]
            }
            asked={asked}
            call={call}
          />
        </div>
      </div>
    </section>
  );
}

const WEIGHT = { green: 0, yellow: 1, vsc: 2, sc: 3, red: 4 };
