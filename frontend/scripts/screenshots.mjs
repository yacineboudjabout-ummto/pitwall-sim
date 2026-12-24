// Takes the pictures in docs/images from a running dashboard: `pitwall serve` with real races
// stored and `pitwall media fetch` done, then `pnpm screenshots`. Nothing in them is drawn by hand.
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const base = process.env.PITWALL_URL ?? "http://localhost:8000";
const out = fileURLToPath(new URL("../../docs/images/", import.meta.url));
const race = `${base}/race/?id=2025-barcelona&driver=PIA`;

const browser = await chromium.launch({
  executablePath: process.env.PITWALL_CHROMIUM,
  args: (process.env.PITWALL_CHROMIUM_ARGS ?? "").split(" ").filter(Boolean),
});
const open = async (width, height, url) => {
  const page = await browser.newPage({ viewport: { width, height } });
  page.setDefaultTimeout(120_000);
  await page.goto(url);
  return page;
};
const save = async (page, name) => {
  await page.waitForTimeout(1500);
  await page.screenshot({
    path: `${out}${name}.jpg`,
    type: "jpeg",
    quality: 86,
  });
};
const drawn = (page, id) =>
  page.locator(`[data-testid=${id}][data-scene="3d"]`).waitFor();

const home = await open(1440, 1240, `${base}/?season=2025`);
await drawn(home, "circuit");
await save(home, "home");

const strategy = await open(1440, 1400, race);
await strategy.getByText("Plans compared").waitFor();
await strategy.waitForFunction(() => !document.querySelector("[role=status]"));
await save(strategy, "strategy");

const lab = await open(1440, 1080, `${race}&view=whatif&s=base,sc24x4,w1.5`);
await lab.getByText("From lap 24 on").waitFor();
await lab.getByTestId("answer").nth(2).waitFor();
await save(lab, "what-if");

const replay = await open(1440, 1060, `${race}&view=replay&at=20`);
await drawn(replay, "replay");
await replay.getByTestId("call").waitFor();
await replay.getByRole("button", { name: "10×" }).click();
await replay.getByRole("button", { name: "Play", exact: true }).click();
await replay.waitForTimeout(3000);
await save(replay, "replay");

// The picture GitHub shows when somebody shares the link: 1280 by 640.
const social = await open(1280, 640, base);
await drawn(social, "circuit");
await save(social, "social-preview");
await browser.close();
