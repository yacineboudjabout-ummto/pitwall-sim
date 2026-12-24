import type { Driver, FieldAdvice, RaceDetail } from "./api";
import { THEME } from "./theme";

export const SORTS = {
  finish: "Finish",
  grid: "Grid",
  gained: "Places gained",
  team: "Team",
} as const;
export type Sort = keyof typeof SORTS;

export function arrange(
  race: RaceDetail,
  sort: Sort,
  filter: string,
): Driver[] {
  const words = filter.trim().toLowerCase();
  const shown = race.drivers.filter(
    (d) =>
      d.status !== "dns" &&
      (!words || `${d.code} ${d.name} ${d.team}`.toLowerCase().includes(words)),
  );
  // `drivers` arrives in finishing order, retirements last.
  const place = new Map(race.drivers.map((d, i) => [d.code, i + 1]));
  const gained = (d: Driver) => (d.grid ?? 99) - place.get(d.code)!;
  const by: Record<Sort, (a: Driver, b: Driver) => number> = {
    finish: () => 0,
    grid: (a, b) => (a.grid ?? 99) - (b.grid ?? 99),
    gained: (a, b) => gained(b) - gained(a),
    team: (a, b) => a.team.localeCompare(b.team),
  };
  return [...shown].sort(by[sort]);
}

export const adviceFor = (field: FieldAdvice | undefined, code: string) =>
  field?.drivers.find((d) => d.driver === code);

/** Whole-number ticks that suit a range of laps. */
export function lapTicks(from: number, to: number, width: number): number[] {
  const room = Math.max(2, Math.floor(width / 48));
  const step = [1, 2, 5, 10, 20].find((s) => (to - from) / s <= room) ?? 25;
  const first = Math.ceil(from / step) * step;
  const ticks = [];
  for (let lap = first; lap <= to; lap += step) ticks.push(lap);
  return ticks;
}

const HEAD = 36;
const FOOT = 30;
const CREDITS =
  "Pit-Wall. Thick bar: what the team did. Thin bar: advised before the race. " +
  "Unofficial, not associated with Formula 1, the FIA or any team.";
const FONT = "Sofia Sans Variable";

/** The page's own font as a rule that needs no network. */
async function fontRule(): Promise<string> {
  const rules = [...document.styleSheets].flatMap((sheet) => [
    ...sheet.cssRules,
  ]);
  const face = rules.find(
    (rule): rule is CSSFontFaceRule =>
      rule instanceof CSSFontFaceRule &&
      rule.style.getPropertyValue("font-family").includes(FONT) &&
      // The Latin part of the font: the only one the chart needs.
      /U\+0+-0*FF/i.test(rule.style.getPropertyValue("unicode-range")),
  );
  const address = face?.style
    .getPropertyValue("src")
    .match(/url\("?([^")]+)"?\)/)?.[1];
  if (!face || !address) throw new Error(`The font ${FONT} is not on the page`);
  const file = await fetch(
    new URL(address, face.parentStyleSheet?.href ?? location.href),
  );
  const data = await new Promise<string>((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result));
    reader.onerror = () => fail(reader.error);
    void file.blob().then((blob) => reader.readAsDataURL(blob), fail);
  });
  return (
    `@font-face{font-family:"${FONT}";font-weight:1 1000;src:url(${data})}` +
    `text{font-family:"${FONT}",sans-serif}`
  );
}

/** Save an SVG element as a file, as SVG or as a PNG at twice its size. */
export async function saveChart(
  svg: SVGSVGElement,
  name: string,
  kind: "svg" | "png",
  title: string,
): Promise<void> {
  const copy = svg.cloneNode(true) as SVGSVGElement;
  copy.querySelectorAll("[data-screen-only]").forEach((node) => node.remove());
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");

  // A saved chart leaves the page, so it carries its title, credits and font with it.
  const { width, height: chartHeight } = svg.viewBox.baseVal;
  const height = HEAD + chartHeight + FOOT;
  copy.setAttribute("viewBox", `0 ${-HEAD} ${width} ${height}`);
  copy.setAttribute("width", String(width));
  copy.setAttribute("height", String(height));
  const add = (tag: string, attributes: Record<string, string | number>) => {
    const node = document.createElementNS(copy.namespaceURI, tag);
    for (const [key, value] of Object.entries(attributes))
      node.setAttribute(key, String(value));
    return node;
  };
  const style = add("style", {});
  style.textContent = await fontRule();
  const heading = add("text", {
    x: 8,
    y: 26 - HEAD,
    "font-size": 22,
    "font-weight": 800,
    fill: THEME.chalk,
  });
  heading.textContent = title;
  const credits = add("text", {
    x: 8,
    y: chartHeight + 18,
    "font-size": 12,
    fill: THEME.mist,
  });
  credits.textContent = CREDITS;
  copy.prepend(
    style,
    add("rect", { y: -HEAD, width, height, fill: THEME.tarmac }),
    heading,
    credits,
  );

  const text = new XMLSerializer().serializeToString(copy);
  const file = new Blob([text], { type: "image/svg+xml;charset=utf-8" });
  if (kind === "svg") return download(file, `${name}.svg`);
  const address = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = address;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = width * 2;
    canvas.height = height * 2;
    canvas.getContext("2d")!.drawImage(image, 0, 0, width * 2, height * 2);
    const png = await new Promise<Blob | null>((done) =>
      canvas.toBlob(done, "image/png"),
    );
    if (png) download(png, `${name}.png`);
  } finally {
    URL.revokeObjectURL(address);
  }
}

function download(file: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
