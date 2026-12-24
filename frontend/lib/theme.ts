/**
 * Every colour and timing in the app. The page reads them as CSS variables (see app/layout.tsx), the
 * SVG charts, Plotly and the 3D scenes read them from here. The rules are in docs/DESIGN.md.
 */
export const THEME = {
  tarmac: "#0b0d11",
  /** Every second row of a chart. */
  stripe: "#10141a",
  wall: "#141920",
  rail: "#262d38",
  /** Grid lines inside charts. */
  grid: "#343d4a",
  edge: "#7a8596",
  chalk: "#f4f6f8",
  mist: "#aab4c2",
  /** The engine's voice, and nothing else. */
  call: "#cbb4ff",
  callQuiet: "#5b5480",
  alarm: "#ff9b8a",
  /** The brand. Never data, and never inside a chart. */
  race: "#f2122f",
  raceDeep: "#d70f28",
} as const;

export const TYRES = {
  SOFT: "#f2575c",
  MEDIUM: "#f0c233",
  HARD: "#e9eef0",
  INTERMEDIATE: "#4fbb70",
  WET: "#5a9ff0",
  UNKNOWN: "#8599a4",
} as const;
/** The rubber itself, in the 3D scene. */
export const RUBBER = {
  wall: "#1b1e23",
  tread: "#24272d",
  grain: "#8b8379",
} as const;
/** Text on any tyre colour. */
export const ON_TYRE = "#0e1217";

export const FLAGS = {
  sc: "#e8a13a",
  vsc: "#c98a2f",
  red: "#f2575c",
  yellow: "#8a7a3a",
  green: "#262d38",
  rain: "#5a9ff0",
} as const;

/** Milliseconds. */
export const MOTION = { quick: 120, move: 320, scene: 900 } as const;

export const cssVariables = {
  "--tarmac": THEME.tarmac,
  "--wall": THEME.wall,
  "--rail": THEME.rail,
  "--edge": THEME.edge,
  "--chalk": THEME.chalk,
  "--mist": THEME.mist,
  "--call": THEME.call,
  "--alarm": THEME.alarm,
  "--race": THEME.race,
  "--race-deep": THEME.raceDeep,
  "--quick": `${MOTION.quick}ms`,
  "--move": `${MOTION.move}ms`,
  "--scene": `${MOTION.scene}ms`,
} as Record<string, string>;

type Rgb = [number, number, number];

const parse = (hex: string): Rgb => {
  const n = parseInt(hex.replace("#", ""), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};

function luminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as Rgb;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(parse(a)), luminance(parse(b))];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/**
 * The same hue, mixed with white until it stands out from a raised surface: 3 is enough for a shape,
 * text needs 4.5.
 */
export function readable(hex: string, least = 4.5): string {
  const own = parse(hex);
  for (let white = 0; white <= 1; white += 0.05) {
    const mixed = own.map((v) => Math.round(v + (255 - v) * white)) as Rgb;
    const text = `#${mixed.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
    if (contrast(text, THEME.wall) >= least) return text;
  }
  return THEME.chalk;
}

/** For teams without a published colour, such as the invented ones. */
const SPARE = [
  "#4cc3b5",
  "#e08a5b",
  "#7fa6e8",
  "#c9c25a",
  "#d98ab0",
  "#8fc46a",
  "#b3a08c",
  "#5fb4d9",
  "#d9a94c",
  "#9aa7b8",
];

/** A team's colour, light enough for bars and other shapes. For text, pass 4.5. */
export function teamColour(
  driver: { team: string; team_colour: string | null },
  least = 3,
): string {
  if (driver.team_colour) return readable(`#${driver.team_colour}`, least);
  const digits = Number(driver.team.match(/\d+/)?.[0] ?? driver.team.length);
  return SPARE[(digits - 1 + SPARE.length) % SPARE.length]!;
}

/** Black or white, whichever is easier to read on this colour. */
export const textOn = (colour: string) =>
  contrast(colour, THEME.tarmac) >= contrast(colour, THEME.chalk)
    ? THEME.tarmac
    : THEME.chalk;
