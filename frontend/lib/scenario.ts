import type { components } from "./schema";
import type { Compound } from "./api";

export type Scenario = Required<components["schemas"]["Scenario"]>;
export type ScenarioEvent = Required<components["schemas"]["ScenarioEvent"]>;

export const AS_EXPECTED: Scenario = {
  events: [],
  wear: 1,
  penalty_s: 0,
  slow_stop_s: 0,
  grid: null,
  start: null,
};
export const MAX_SCENARIOS = 4;

const LETTER: Record<Compound, string> = { SOFT: "S", MEDIUM: "M", HARD: "H" };
const COMPOUND = Object.fromEntries(
  Object.entries(LETTER).map(([name, letter]) => [letter, name]),
) as Record<string, Compound>;

/**
 * A scenario as a short, readable piece of the address, such as "sc24x4_w1.3_p5".
 * "base" is the race as expected.
 */
export function encode(s: Scenario): string {
  const parts = [
    ...s.events.map((e) => `${e.kind}${e.lap}x${e.laps}`),
    s.wear === 1 ? "" : `w${s.wear}`,
    s.penalty_s ? `p${s.penalty_s}` : "",
    s.slow_stop_s ? `d${s.slow_stop_s}` : "",
    s.start ? `t${LETTER[s.start]}` : "",
    s.grid ? `g${s.grid}` : "",
  ].filter(Boolean);
  return parts.join("_") || "base";
}

const number = (text: string, low: number, high: number) =>
  Math.min(high, Math.max(low, Number(text) || 0));

/** Read a scenario back. Unknown pieces are skipped, and numbers kept within limits. */
export function decode(text: string): Scenario {
  const found: Scenario = { ...AS_EXPECTED, events: [] };
  for (const part of text.split("_")) {
    const event = /^(sc|vsc|red)(\d+)x(\d+)$/.exec(part);
    if (event && found.events.length < 4) {
      found.events.push({
        kind: event[1] as ScenarioEvent["kind"],
        lap: number(event[2]!, 1, 100),
        laps: number(event[3]!, 1, 20),
      });
      continue;
    }
    const value = part.slice(1);
    if (/^w[\d.]+$/.test(part)) found.wear = number(value, 0, 3);
    else if (/^p[\d.]+$/.test(part)) found.penalty_s = number(value, 0, 60);
    else if (/^d[\d.]+$/.test(part)) found.slow_stop_s = number(value, 0, 60);
    else if (/^g\d+$/.test(part)) found.grid = number(value, 1, 30);
    else if (/^t[SMH]$/.test(part)) found.start = COMPOUND[value]!;
  }
  return found;
}

const KIND = { sc: "Safety Car", vsc: "VSC", red: "Red flag" };

export function describe(s: Scenario): string {
  const parts = [
    ...s.events.map((e) =>
      e.kind === "red"
        ? `Red flag on lap ${e.lap}`
        : `${KIND[e.kind]} on lap ${e.lap} for ${e.laps}`,
    ),
    s.wear === 1 ? "" : `tyre wear ×${s.wear}`,
    s.penalty_s ? `${s.penalty_s} s penalty` : "",
    s.slow_stop_s ? `stop ${s.slow_stop_s} s slower` : "",
    s.start ? `start on ${s.start.toLowerCase()}` : "",
    s.grid ? `from P${s.grid}` : "",
  ].filter(Boolean);
  const text = parts.join(", ") || "As expected";
  return text[0]!.toUpperCase() + text.slice(1);
}
