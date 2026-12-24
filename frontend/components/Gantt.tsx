"use client";

import {
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import type {
  Advice,
  Driver,
  FieldAdvice,
  RaceDetail,
  Stint,
  Strategy,
} from "@/lib/api";
import {
  COMPOUNDS,
  ON_COMPOUND,
  finishText,
  lapTime,
  planBars,
  signed,
} from "@/lib/format";
import { adviceFor, lapTicks } from "@/lib/gantt";
import { useWidth } from "@/lib/hooks";
import { usePhotos } from "@/lib/media";
import { useGlide, useTween } from "@/lib/motion";
import { FLAGS, teamColour, textOn, THEME } from "@/lib/theme";

const TOP = 56;
const ACTUAL = 18;
const ADVISED = 14;
const PAIR = ACTUAL + ADVISED + 14;
const INK = THEME;
const FONT = "'Sofia Sans Variable', 'Arial Narrow', sans-serif";
const BANDS = {
  sc: { letter: "SC", name: "Safety Car", fill: FLAGS.sc },
  vsc: { letter: "VSC", name: "Virtual Safety Car", fill: FLAGS.sc },
  red: { letter: "RED", name: "Red flag", fill: FLAGS.red },
  yellow: { letter: "", name: "Yellow flag", fill: "" },
  green: { letter: "", name: "Green", fill: "" },
} as const;

type Tip = { x: number; y: number; lines: string[] };

export interface GanttProps {
  race: RaceDetail;
  drivers: Driver[];
  field?: FieldAdvice;
  /** Full advice for the selected car, with its pit windows. */
  advice?: Advice;
  selected: string;
  onSelect: (code: string) => void;
  /** The selected car's advised plan as the user has dragged it. */
  edited?: Strategy;
  onMoveStop: (stop: number, lap: number) => void;
  range: [number, number];
  onRange: (range: [number, number]) => void;
  svgRef: React.RefObject<SVGSVGElement | null>;
}

/** One pair of rows per car: what the team did, and what the engine advised before the race. */
export function Gantt(props: GanttProps) {
  const { race, drivers, field, advice, selected, range, svgRef } = props;
  const [box, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>();
  const [brush, setBrush] = useState<[number, number]>();
  const drag = useRef<{ stop: number } | null>(null);
  const ids = useId().replaceAll(":", "");

  const photos = usePhotos();
  const faces =
    width >= 560 && drivers.some((d) => photos.get("driver", d.photo));
  const left = width < 560 ? 56 : faces ? 160 : 122;
  const plot = Math.max(width - left - 14, 100);
  // Zooming slides the laps to their new places.
  const [from = 1, to = race.laps] = useTween(range);
  const tops = useMemo(
    () => new Map(drivers.map((d, i) => [d.code, TOP + i * PAIR])),
    [drivers],
  );
  const glide = useGlide(tops);
  const perLap = plot / (to - from + 1);
  const x = (lap: number) => left + (lap - from) * perLap;
  const lapAt = (clientX: number) => {
    const area = svgRef.current!.getBoundingClientRect();
    const scale = width / area.width;
    const lap = from + ((clientX - area.left) * scale - left) / perLap;
    return Math.min(range[1], Math.max(range[0], Math.floor(lap)));
  };
  const height = TOP + drivers.length * PAIR + 26;
  const stints = useMemo(
    () => Map.groupBy(race.stints, (s) => s.driver),
    [race],
  );
  const stops = useMemo(() => Map.groupBy(race.stops, (s) => s.driver), [race]);
  const periods = race.periods.filter((p) => BANDS[p.status].letter);
  const wet = ranges(race.wet_laps);

  const show = (event: PointerEvent, lines: string[]) => {
    const area = box.current!.getBoundingClientRect();
    setTip({
      x: Math.min(event.clientX - area.left + 14, area.width - 210),
      y: event.clientY - area.top + 16,
      lines,
    });
  };

  const bar = (
    key: string,
    first: number,
    last: number,
    compound: Stint["compound"],
    y: number,
    size: number,
    lines: string[],
    faint = false,
  ) => {
    const a = Math.max(first, from);
    const b = Math.min(last, to);
    if (b < a) return null;
    const w = Math.max((b - a + 1) * perLap - 1.5, 1);
    const { letter, colour } = COMPOUNDS[compound];
    return (
      <g
        key={key}
        onPointerMove={(e) => show(e, lines)}
        onPointerLeave={() => setTip(undefined)}
      >
        <rect
          className="draw-in"
          x={x(a)}
          y={y}
          width={w}
          height={size}
          rx={2}
          fill={colour}
          fillOpacity={faint ? 0.78 : 1}
        />
        {w > 13 && (
          <text
            x={x(a) + 5}
            y={y + size / 2}
            dominantBaseline="central"
            fontSize={size * 0.74}
            fontWeight={800}
            fill={ON_COMPOUND}
          >
            {letter}
            {w > 46 ? ` ${last - first + 1}` : ""}
          </text>
        )}
      </g>
    );
  };

  return (
    <div ref={box} className="relative w-full select-none">
      {width > 0 && (
        <svg
          ref={svgRef}
          role="group"
          aria-label={`Strategies of ${drivers.length} cars, laps ${range[0]} to ${range[1]}`}
          viewBox={`0 0 ${width} ${height}`}
          width={width}
          height={height}
          fontFamily={FONT}
          data-testid="gantt"
        >
          <defs>
            <pattern
              id={`${ids}h`}
              width="7"
              height="7"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(45)"
            >
              <rect width="7" height="7" fill={FLAGS.sc} fillOpacity="0.13" />
              <rect width="2.5" height="7" fill={FLAGS.sc} fillOpacity="0.4" />
            </pattern>
          </defs>
          <rect width={width} height={height} fill={THEME.tarmac} />

          {drivers.map((d, i) => (
            <rect
              key={d.code}
              x={0}
              y={TOP + i * PAIR}
              width={width}
              height={PAIR}
              fill={
                d.code === selected
                  ? THEME.rail
                  : i % 2
                    ? THEME.stripe
                    : THEME.tarmac
              }
              onClick={() => props.onSelect(d.code)}
            />
          ))}

          {wet.map(([a, b]) => band(`w${a}`, a, b, FLAGS.rain, 0.18, "RAIN"))}
          {periods.map((p) =>
            band(
              `${p.status}${p.lap_start}`,
              p.lap_start,
              p.lap_end,
              p.status === "vsc" ? `url(#${ids}h)` : BANDS[p.status].fill,
              p.status === "vsc" ? 1 : 0.3,
              BANDS[p.status].letter,
            ),
          )}

          {lapTicks(range[0], range[1], plot)
            .filter((lap) => lap >= from && lap <= to)
            .map((lap) => (
              <g key={lap} pointerEvents="none">
                <line
                  x1={x(lap) + perLap / 2}
                  x2={x(lap) + perLap / 2}
                  y1={TOP}
                  y2={height - 24}
                  stroke={THEME.grid}
                  strokeWidth={0.6}
                />
                {[TOP - 8, height - 9].map((y) => (
                  <text
                    key={y}
                    x={x(lap) + perLap / 2}
                    y={y}
                    textAnchor="middle"
                    fontSize={12}
                    fill={INK.mist}
                  >
                    {lap}
                  </text>
                ))}
              </g>
            ))}
          {[TOP - 8, height - 9].map((y) => (
            <text key={y} x={8} y={y} fontSize={12} fill={INK.mist}>
              Lap
            </text>
          ))}

          {drivers.map((d, i) => {
            const y = 5;
            const mine = d.code === selected;
            const own = adviceFor(field, d.code);
            const plan = mine
              ? (props.edited ?? advice?.plan.strategy ?? own?.plan.strategy)
              : own?.plan.strategy;
            return (
              <g
                key={d.code}
                ref={glide(d.code)}
                transform={`translate(0 ${TOP + i * PAIR})`}
              >
                <rect
                  x={0}
                  y={1}
                  width={3}
                  height={PAIR - 2}
                  fill={teamColour(d)}
                />
                <g
                  role="button"
                  tabIndex={0}
                  aria-pressed={mine}
                  aria-label={`${d.code} ${gridText(d)}, ${d.name}, ${finishText(d)}`}
                  onClick={() => props.onSelect(d.code)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      props.onSelect(d.code);
                    }
                  }}
                  style={{ cursor: "pointer" }}
                >
                  <rect
                    x={2}
                    y={y - 3}
                    width={left - 8}
                    height={PAIR - 4}
                    fill="transparent"
                  />
                  {faces && <Face driver={d} />}
                  <text
                    x={faces ? 52 : 11}
                    y={y + 14}
                    fontSize={17}
                    fontWeight={800}
                    fill={INK.chalk}
                  >
                    {d.code}
                  </text>{" "}
                  {left > 60 && (
                    <text
                      x={left - 12}
                      y={y + 14}
                      textAnchor="end"
                      fontSize={13}
                      fill={INK.mist}
                    >
                      {gridText(d)}
                    </text>
                  )}
                </g>
                {(stints.get(d.code) ?? [])
                  .filter((s) => s.lap_end >= s.lap_start)
                  .map((s) =>
                    bar(
                      `${s.stint}`,
                      s.lap_start,
                      s.lap_end,
                      s.compound,
                      y,
                      ACTUAL,
                      stintLines(d, s),
                    ),
                  )}
                {(stops.get(d.code) ?? [])
                  .filter((s) => s.lap >= from && s.lap <= to)
                  .map((s) => (
                    <g
                      key={`s${s.lap}`}
                      onPointerMove={(e) =>
                        show(e, [
                          `${d.code} stops on lap ${s.lap}`,
                          s.stationary_s === null
                            ? "Stationary time not published"
                            : `Stationary ${s.stationary_s.toFixed(1)} s`,
                          s.places_lost === null
                            ? ""
                            : `Places lost: ${s.places_lost}`,
                        ])
                      }
                      onPointerLeave={() => setTip(undefined)}
                    >
                      <rect
                        x={x(s.lap + 1) - 6}
                        y={y - 3}
                        width={10}
                        height={ACTUAL + 6}
                        fill="transparent"
                      />
                      <rect
                        x={x(s.lap + 1) - 2.2}
                        y={y - 3}
                        width={3}
                        height={ACTUAL + 6}
                        fill={THEME.tarmac}
                      />
                      <rect
                        x={x(s.lap + 1) - 1.4}
                        y={y - 3}
                        width={1.6}
                        height={ACTUAL + 6}
                        fill={INK.chalk}
                      />
                    </g>
                  ))}
                {plan && (
                  <g data-testid={mine ? "advised" : undefined}>
                    <rect
                      x={left - 5}
                      y={y + ACTUAL + 3}
                      width={3}
                      height={ADVISED}
                      fill={INK.call}
                    />
                    {planBars(plan, race.laps).map((b) =>
                      bar(
                        `p${b.from}`,
                        b.from,
                        b.to,
                        b.compound,
                        y + ACTUAL + 3,
                        ADVISED,
                        [
                          `${d.code}, advised before the race`,
                          `${COMPOUNDS[b.compound].name}, laps ${b.from} to ${b.to}`,
                        ],
                        true,
                      ),
                    )}
                    {mine &&
                      !props.edited &&
                      advice?.windows.map((w) => {
                        const a = Math.max(from, w.laps[0]!);
                        const b = Math.min(to, w.laps.at(-1)!);
                        return b < a ? null : (
                          <rect
                            key={w.stop}
                            x={x(a)}
                            y={y + ACTUAL + ADVISED + 5}
                            width={(b - a + 1) * perLap}
                            height={4}
                            fill={INK.call}
                          />
                        );
                      })}
                    {mine &&
                      (plan.stops ?? []).map((s, k) =>
                        handle(plan, k, s.lap, y + ACTUAL + 3),
                      )}
                  </g>
                )}
              </g>
            );
          })}

          {/* Dragging over the head of the chart zooms in. */}
          <rect
            data-screen-only=""
            x={left}
            y={0}
            width={plot}
            height={TOP - 4}
            fill="transparent"
            style={{ cursor: "crosshair", touchAction: "none" }}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              const lap = lapAt(e.clientX);
              setBrush([lap, lap]);
            }}
            onPointerMove={(e) =>
              brush && setBrush([brush[0], lapAt(e.clientX)])
            }
            onPointerUp={() => {
              if (brush) {
                const [a, b] = [Math.min(...brush), Math.max(...brush)];
                if (b - a >= 4) props.onRange([a, b]);
              }
              setBrush(undefined);
            }}
          />
          {brush && (
            <rect
              data-screen-only=""
              x={x(Math.min(...brush))}
              y={0}
              width={(Math.abs(brush[1] - brush[0]) + 1) * perLap}
              height={height - 24}
              fill={INK.chalk}
              fillOpacity={0.16}
              pointerEvents="none"
            />
          )}
        </svg>
      )}
      {tip && (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 w-52 rounded bg-chalk px-3 py-2 text-sm text-tarmac shadow-lg"
          style={{ left: Math.max(0, tip.x), top: tip.y }}
        >
          {tip.lines.filter(Boolean).map((line, i) => (
            <p key={line} className={i ? "" : "font-bold"}>
              {line}
            </p>
          ))}
        </div>
      )}
    </div>
  );

  function band(
    key: string,
    first: number,
    last: number,
    fill: string,
    opacity: number,
    letter: string,
  ) {
    const a = Math.max(first, from);
    const b = Math.min(last, to);
    if (b < a) return null;
    const w = (b - a + 1) * perLap;
    return (
      <g key={key} pointerEvents="none">
        <rect
          x={x(a)}
          y={TOP - 30}
          width={w}
          height={height - TOP + 6}
          fill={fill}
          fillOpacity={opacity}
        />
        <text
          x={x(a) + w / 2}
          y={TOP - 35}
          textAnchor="middle"
          fontSize={13}
          fontWeight={700}
          fill={INK.chalk}
        >
          {letter}
        </text>
      </g>
    );
  }

  /** A stop the user can drag, or move with the arrow keys. */
  function handle(plan: Strategy, index: number, lap: number, y: number) {
    if (lap < from || lap > to) return null;
    const all = plan.stops ?? [];
    const low = (all[index - 1]?.lap ?? 0) + 1;
    const high = (all[index + 1]?.lap ?? race.laps) - 1;
    const move = (next: number) =>
      props.onMoveStop(index, Math.min(high, Math.max(low, next)));
    const keys: Record<string, number> = {
      ArrowLeft: lap - 1,
      ArrowRight: lap + 1,
      PageDown: lap - 5,
      PageUp: lap + 5,
    };
    return (
      <g
        key={`h${index}`}
        data-screen-only=""
        role="slider"
        tabIndex={0}
        aria-label={`Stop ${index + 1} of ${selected}`}
        aria-valuemin={low}
        aria-valuemax={high}
        aria-valuenow={lap}
        aria-valuetext={`Lap ${lap}`}
        style={{ cursor: "ew-resize", touchAction: "none" }}
        onKeyDown={(e: KeyboardEvent) => {
          const next = keys[e.key];
          if (next !== undefined) {
            e.preventDefault();
            move(next);
          }
        }}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { stop: index };
          setTip(undefined);
        }}
        onPointerMove={(e) => {
          if (drag.current?.stop === index) move(lapAt(e.clientX));
        }}
        onPointerUp={() => (drag.current = null)}
      >
        <rect
          x={x(lap + 1) - 13}
          y={y - 6}
          width={26}
          height={ADVISED + 12}
          fill="transparent"
        />
        <rect
          x={x(lap + 1) - 5}
          y={y - 3}
          width={9}
          height={ADVISED + 6}
          rx={3}
          fill={INK.call}
          stroke={THEME.tarmac}
          strokeWidth={1.5}
        />
      </g>
    );
  }
}

/** Grid slot and finishing place, such as "7 to 3". */
const gridText = (d: Driver) => `${d.grid ?? "pit"} to ${d.finish ?? "out"}`;

function stintLines(driver: Driver, s: Stint): string[] {
  const age = s.age_at_start ? `, ${s.age_at_start} laps old` : ", new";
  return [
    `${driver.code}, ${COMPOUNDS[s.compound].name}${age}`,
    `Laps ${s.lap_start} to ${s.lap_end}`,
    s.pace_s === null
      ? "Too short to judge the pace"
      : `Pace ${lapTime(s.pace_s)}`,
    s.loss_per_lap_s === null
      ? ""
      : `${signed(s.loss_per_lap_s, 3)} s per lap, fuel included`,
    `Tyres did ${s.age_at_start + s.lap_end - s.lap_start + 1} laps`,
  ];
}

function ranges(laps: number[]): [number, number][] {
  const found: [number, number][] = [];
  for (const lap of laps) {
    const last = found.at(-1);
    if (last && last[1] === lap - 1) last[1] = lap;
    else found.push([lap, lap]);
  }
  return found;
}

/** Not part of a saved chart: a picture has its own licence, and the code says who it is. */
function Face({ driver }: { driver: Driver }) {
  const photo = usePhotos().get("driver", driver.photo);
  const colour = teamColour(driver);
  return (
    <g data-screen-only="" aria-hidden="true">
      {photo ? (
        <image href={photo.small} x={6} y={3} width={40} height={40} />
      ) : (
        <>
          <rect x={6} y={3} width={40} height={40} fill={colour} />
          <text
            x={26}
            y={30}
            textAnchor="middle"
            fontSize={20}
            fontWeight={900}
            fill={textOn(colour)}
          >
            {driver.number}
          </text>
        </>
      )}
    </g>
  );
}
