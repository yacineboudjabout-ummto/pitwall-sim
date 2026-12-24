import type { Tyres } from "./api";

/** Seconds a lap at which the drawn tread is gone. The drawing says that the depth is exaggerated. */
export const BALD_S = 3.5;

/** What the engine expects of a tyre at this age, straight from its curve. */
export function lossAt(curve: Tyres["curves"][number], age: number) {
  const point = curve.curve[Math.min(Math.round(age), curve.curve.length - 1)]!;
  return { ...point, worn: Math.min(1, Math.max(0, point.middle / BALD_S)) };
}
