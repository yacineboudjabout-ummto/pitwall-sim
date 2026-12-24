import type { Driver, Timing } from "./api";
import { stationAt } from "./track";

/** Metres between grid slots, and drawn length of the pit lane before and after the line. */
const SLOT_M = 8;
const LANE_M = 170;

export interface Car {
  code: string;
  grid: number;
  /** Did not finish: leaves the road after its last lap. */
  retired: boolean;
  /** Seconds at which each lap began, then the end of the last one. */
  marks: number[];
  /** By lap in which the car enters, in seconds. */
  pits: Map<number, { enters: number; leaves: number }>;
}

export interface Clockwork {
  cars: Car[];
  /** Red flags: the cars wait where they are. */
  halts: { from: number; to: number }[];
  duration: number;
  /** A usual lap, in seconds. */
  usual: number;
  /** Share of the lap time gone at each station, and the length of the lap. */
  time: number[];
  length: number;
}

export interface Place {
  /** Laps driven, with a fraction: 3.5 is half way round the fourth lap. */
  progress: number;
  /** Where on the circuit, from 0 to 1. */
  spot: number;
  lap: number;
  inPit: boolean;
  /** Before the lights, on track, or no longer timed. */
  state: "grid" | "racing" | "done";
}

export function clockwork(
  timing: Timing,
  drivers: Driver[],
  time: number[],
  length: number,
): Clockwork {
  const known = new Map(drivers.map((d) => [d.code, d]));
  return {
    cars: timing.cars.map((c, i) => ({
      code: c.driver,
      grid: known.get(c.driver)?.grid ?? i + 1,
      retired: known.get(c.driver)?.status !== "finished",
      marks: c.marks,
      pits: new Map(
        timing.pits
          .filter((p) => p.driver === c.driver)
          .map((p) => [p.lap, { enters: p.enters_s, leaves: p.leaves_s }]),
      ),
    })),
    halts: timing.periods
      .filter((p) => p.status === "red")
      .map((p) => ({ from: p.starts_s, to: p.ends_s })),
    duration: timing.duration_s,
    usual: usualLap(timing),
    time,
    length,
  };
}

/** Index of the lap being driven at this time: 0 for the first. */
export function lapIndex(marks: number[], now: number): number {
  let [low, high] = [0, marks.length];
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (marks[middle]! <= now) low = middle;
    else high = middle;
  }
  return low;
}

/**
 * Where a car is. Only its crossings of the line are measured. In between it follows the speeds of
 * one real lap, stretched to its own lap time.
 */
export function placeAt(work: Clockwork, car: Car, now: number): Place {
  const { marks } = car;
  const n = marks.length - 1;
  // Grid slots lie behind the line, so the first lap is a little longer.
  const behind = -(car.grid * SLOT_M) / work.length;
  if (now <= marks[0]!)
    return {
      progress: behind,
      spot: 1 + behind,
      lap: 1,
      inPit: false,
      state: "grid",
    };
  if (now >= marks[n]!)
    return { progress: n, spot: 0, lap: n, inPit: false, state: "done" };

  const i = lapIndex(marks, now);
  const [start, end] = [marks[i]!, marks[i + 1]!];
  const lane = LANE_M / work.length;
  const enters = car.pits.get(i + 1);
  const leaves = car.pits.get(i);
  const entry = enters && enters.enters > start && enters.enters < end;
  const exit = leaves && leaves.leaves > start && leaves.leaves < end;
  const place = (spot: number, inPit = false): Place => ({
    progress: i + (i === 0 ? behind * (1 - spot) : 0) + spot,
    spot: i === 0 ? (1 + behind * (1 - spot) + spot) % 1 : spot % 1,
    lap: i + 1,
    inPit,
    state: "racing",
  });

  if (exit && now < leaves.leaves)
    return place((lane * (now - start)) / (leaves.leaves - start), true);
  if (entry && now >= enters.enters)
    return place(
      1 - lane + (lane * (now - enters.enters)) / (end - enters.enters),
      true,
    );
  const from = exit ? leaves.leaves : start;
  const to = entry ? enters.enters : end;
  const first = exit ? shareAt(work.time, lane) : 0;
  const last = entry ? shareAt(work.time, 1 - lane) : 1;
  // A lap under a red flag still needs the time to be driven.
  const whole = halted(work, from, to);
  const least = Math.min(work.usual * (last - first), to - from);
  const rest = whole > 0 ? Math.min(1, (to - from - least) / whole) : 1;
  const stood = halted(work, from, now) * rest;
  const driving = to - from - whole * rest;
  const share =
    first +
    (last - first) *
      Math.min(1, driving > 0 ? (now - from - stood) / driving : 1);
  return place(stationAt(work.time, share) / work.time.length);
}

/** Seconds of red flag between two moments. */
function halted(work: Clockwork, from: number, to: number): number {
  let sum = 0;
  for (const h of work.halts)
    sum += Math.max(0, Math.min(to, h.to) - Math.max(from, h.from));
  return sum;
}

function usualLap(timing: Timing): number {
  const laps = timing.cars.flatMap((c) =>
    c.marks.slice(1).map((m, i) => m - c.marks[i]!),
  );
  laps.sort((a, b) => a - b);
  return laps[laps.length >> 1] ?? 90;
}

function shareAt(time: number[], spot: number): number {
  const at = spot * time.length;
  const low = Math.floor(at);
  const next = low + 1 < time.length ? time[low + 1]! : 1;
  return (time[low] ?? 1) + (next - (time[low] ?? 1)) * (at - low);
}

export interface Row {
  code: string;
  place: Place;
  /** Behind the leader at the last line both have crossed, as measured. */
  gap: number | null;
  /** Whole laps behind the leader. */
  lapsDown: number;
  out: boolean;
}

/** The timing tower: cars in the order in which they are on the road, retired ones last. */
export function standings(work: Clockwork, now: number): Row[] {
  const rows = work.cars.map((car) => ({
    car,
    place: placeAt(work, car, now),
  }));
  const gone = (r: (typeof rows)[number]) =>
    r.car.retired && r.place.state === "done";
  rows.sort((a, b) => {
    const out = Number(gone(a)) - Number(gone(b));
    if (out) return out;
    const ahead = b.place.progress - a.place.progress;
    // Once over the line for the last time, the earlier car is ahead.
    return Math.abs(ahead) > 1e-9
      ? ahead
      : a.car.marks.at(-1)! - b.car.marks.at(-1)!;
  });
  const leader = rows[0]?.car;
  return rows.map(({ car, place }) => {
    const laps =
      place.state === "done"
        ? car.marks.length - 1
        : Math.max(0, place.lap - 1);
    const [own, first] = [car.marks[laps], leader?.marks[laps]];
    const front = rows[0]?.place.progress ?? 0;
    return {
      code: car.code,
      place,
      out: gone({ car, place }),
      gap:
        laps > 0 && own !== undefined && first !== undefined
          ? own - first
          : null,
      lapsDown: Math.max(0, Math.floor(front - place.progress + 1e-6)),
    };
  });
}

/** Race time as 1:02:03. */
export function raceClock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const two = (n: number) => String(n).padStart(2, "0");
  return `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}
