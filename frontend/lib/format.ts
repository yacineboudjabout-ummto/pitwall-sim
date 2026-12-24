import type { AnyCompound, Driver, Strategy } from "./api";
import { TYRES } from "./theme";

export const COMPOUNDS: Record<
  AnyCompound,
  { letter: string; name: string; colour: string }
> = {
  SOFT: { letter: "S", name: "Soft", colour: TYRES.SOFT },
  MEDIUM: { letter: "M", name: "Medium", colour: TYRES.MEDIUM },
  HARD: { letter: "H", name: "Hard", colour: TYRES.HARD },
  INTERMEDIATE: {
    letter: "I",
    name: "Intermediate",
    colour: TYRES.INTERMEDIATE,
  },
  WET: { letter: "W", name: "Wet", colour: TYRES.WET },
  UNKNOWN: { letter: "?", name: "Unknown", colour: TYRES.UNKNOWN },
};
export { ON_TYRE as ON_COMPOUND } from "./theme";

/** 91.234 as 1:31.234 */
export function lapTime(seconds: number | null): string {
  if (seconds === null) return "no time";
  const minutes = Math.floor(seconds / 60);
  const rest = (seconds - minutes * 60).toFixed(3).padStart(6, "0");
  return minutes ? `${minutes}:${rest}` : rest;
}

export function signed(value: number, digits = 1): string {
  const text = Math.abs(value).toFixed(digits);
  // No sign on a zero that is only zero after rounding.
  if (Number(text) === 0) return text;
  return (value > 0 ? "+" : "\u2212") + text;
}

export const percent = (value: number) =>
  value > 0 && value < 0.005 ? "<1%" : `${Math.round(value * 100)}%`;

export function finishText(driver: Driver): string {
  const words = { dnf: "Out", dns: "Did not start", dsq: "Disqualified" };
  if (driver.status === "finished") return `P${driver.finish}`;
  if (driver.status === "unclassified") return "Unclassified";
  return words[driver.status];
}

/** Reasons name plans with their rules. Every advised plan reacts, so that is only noise here. */
export const plain = (reason: string) =>
  reason.replaceAll(" (reacts to SC/VSC)", "");

/** "M, lap 22 H" reads like a pit board. */
export function planText(plan: Strategy): string {
  const letter = (c: AnyCompound) => COMPOUNDS[c].letter;
  return [
    letter(plan.start),
    ...(plan.stops ?? []).map((s) => `lap ${s.lap} ${letter(s.compound)}`),
  ].join(", ");
}

export interface Bar {
  compound: AnyCompound;
  from: number;
  to: number;
}

/** Stints of a plan as laps, both ends included. */
export function planBars(plan: Strategy, laps: number): Bar[] {
  const stops = plan.stops ?? [];
  const starts = [1, ...stops.map((s) => s.lap + 1)];
  const compounds = [plan.start, ...stops.map((s) => s.compound)];
  return starts.map((from, i) => ({
    compound: compounds[i]!,
    from,
    to: (starts[i + 1] ?? laps + 1) - 1,
  }));
}
