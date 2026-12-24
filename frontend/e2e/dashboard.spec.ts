import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const RACE = "/race/?id=synthetic-demo&driver=S04";
const VIEWS = [
  "strategy",
  "whatif",
  "outcomes",
  "tyres",
  "undercut",
  "replay",
  "overview",
];

const open = async (page: Page, view = "strategy", extra = "") => {
  await page.goto(`${RACE}&view=${view}${extra}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
};

test("the demo opens without a login and says it is synthetic", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Demo, invented data")).toBeVisible();
  await page.getByRole("link", { name: /Demo Grand Prix/ }).click();
  await expect(page.getByText("This race is synthetic.")).toBeVisible();
  await expect(page.getByTestId("gantt")).toBeVisible();
  await expect(page.getByText("not associated with Formula 1")).toBeVisible();
  // Advice for every car arrives under what each team did.
  await expect(page.getByText("Plans compared")).toBeVisible();
  await expect(page.getByTestId("advised")).toBeVisible();
});

test("a Safety Car on lap 24 changes the recommendation", async ({ page }) => {
  await open(page, "whatif", "&s=tH");
  const column = page.getByTestId("scenario").first();
  const answer = column.getByTestId("answer");
  await expect(answer).toContainText("H");
  const before = await answer.innerText();

  await page.getByRole("button", { name: "Add an event" }).click();
  const lap = page.getByLabel("From lap");
  await lap.fill("24");
  await lap.press("Enter");
  await expect(page).toHaveURL(/sc24x4/);
  await expect(column.getByText("From lap 24 on")).toBeVisible();
  await expect(answer).toContainText("24");
  expect(await answer.innerText()).not.toBe(before);

  // The address holds the scenario, so a shared link shows the same thing.
  const shared = await answer.innerText();
  await page.reload();
  await expect(column.getByText("From lap 24 on")).toBeVisible();
  expect(await answer.innerText()).toBe(shared);
});

test("a stop moved with the keyboard is simulated again", async ({ page }) => {
  await open(page);
  const stop = page.getByRole("slider", { name: "Stop 1 of S04" });
  await expect(stop).toBeVisible();
  const lap = Number(await stop.getAttribute("aria-valuenow"));
  await stop.focus();
  for (let i = 0; i < 6; i++) await page.keyboard.press("ArrowRight");
  await expect(stop).toHaveAttribute("aria-valuenow", String(lap + 6));
  const edited = page.getByTestId("edited");
  await expect(edited).toContainText(`lap ${lap + 6}`);
  await expect(edited).toContainText("average place");
  await page.getByRole("button", { name: "Back to the advice" }).click();
  await expect(edited).toBeHidden();
});

test("the chart zooms, sorts, filters and saves", async ({ page }) => {
  await open(page);
  const chart = page.getByTestId("gantt");
  await expect(chart).toHaveAccessibleName(/20 cars, laps 1 to 50/);
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(chart).not.toHaveAccessibleName(/laps 1 to 50/);
  await page.getByRole("button", { name: "Whole race" }).click();
  await expect(chart).toHaveAccessibleName(/laps 1 to 50/);

  await page.getByLabel("Sort by").selectOption("grid");
  await expect(page).toHaveURL(/sort=grid/);
  await page.getByLabel("Driver or team").fill("Synthetic Team 3");
  await expect(chart).toHaveAccessibleName(/2 cars/);
  await page.getByLabel("Driver or team").fill("nobody");
  await expect(page.getByText("No driver or team matches")).toBeVisible();
  await page.getByLabel("Driver or team").fill("");

  for (const kind of ["SVG", "PNG"]) {
    const saved = page.waitForEvent("download");
    await page.getByRole("button", { name: `Save ${kind}` }).click();
    expect((await saved).suggestedFilename()).toBe(
      `pit-wall-synthetic-demo.${kind.toLowerCase()}`,
    );
  }
});

test("the replay asks for a call on each lap", async ({ page }) => {
  await open(page, "replay", "&at=15");
  await expect(page.getByTestId("call")).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(
    page.getByRole("heading", { name: "Lap 16 of 50" }),
  ).toBeVisible();
  await expect(page.getByTestId("call")).toBeVisible();
});

test("the replay plays, changes speed and view, and follows another car", async ({
  page,
}) => {
  await open(page, "replay", "&at=12");
  const scene = page.getByTestId("replay");
  await expect(scene).toBeVisible();
  const clock = async () => Number(await scene.getAttribute("data-clock"));
  const before = await clock();
  await page.getByRole("button", { name: "10×" }).click();
  await expect(
    page.getByRole("button", { name: "10×", pressed: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect.poll(clock).toBeGreaterThan(before + 5);
  await page.getByRole("button", { name: "Pause" }).click();
  const paused = await clock();
  await page.waitForTimeout(500);
  expect(await clock()).toBeCloseTo(paused, 0);

  await page.getByRole("slider", { name: "Lap", exact: true }).fill("25");
  await expect(
    page.getByRole("heading", { name: "Lap 25 of 50" }),
  ).toBeVisible();
  await expect(page.getByTestId("flag")).toHaveText("Safety Car");
  await expect(page).toHaveURL(/at=25/);

  const tower = page.getByRole("list", { name: "Order on track" });
  await expect(tower.getByRole("button")).toHaveCount(20);
  await tower.getByRole("button", { name: /S07/ }).click();
  await expect(page).toHaveURL(/driver=S07/);
  await expect(page.getByText("Between two crossings its")).toBeVisible();
});

test("the replay never runs ahead of the engine's call", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((done) => (release = done));
  await page.route("**/call", async (route) => {
    if (route.request().postDataJSON().lap === 13) await held;
    await route.continue();
  });
  await open(page, "replay", "&at=12");
  await expect(page.getByTestId("call")).toBeVisible();
  await page.getByRole("button", { name: "60×" }).click();
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect(page.getByText("Waiting for the engine's call")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Lap 13 of 50" }),
  ).toBeVisible();
  release();
  await expect(
    page.getByRole("heading", { name: "Lap 14 of 50" }),
  ).toBeVisible();
});

test("tyre numbers follow the slider", async ({ page }) => {
  await open(page, "tyres");
  const loss = page.getByTestId("loss-SOFT");
  await expect(loss).toContainText("slower a lap");
  const slider = page.getByRole("slider", { name: /old/ });
  await slider.fill("0");
  await expect(loss).toContainText("0.0 s");
  await slider.fill("20");
  await expect(loss).not.toContainText("0.0 s slower");
});

test("a driver is picked with the keyboard, and the choice is in the address", async ({
  page,
}) => {
  await open(page);
  const own = page.getByRole("radio", { name: /^S04,/ });
  await expect(own).toBeChecked();
  await own.focus();
  await page.keyboard.press("ArrowRight");
  await expect(own).not.toBeChecked();
  await expect(page).not.toHaveURL(/driver=S04/);
  await expect(page.getByRole("radio", { checked: true })).toBeFocused();
});

test("the first page finds races and says when there are none", async ({
  page,
}) => {
  await page.goto("/");
  const search = page.getByLabel("Find a race or circuit");
  await search.fill("synthetic ring");
  await expect(
    page.getByRole("link", { name: /Demo Grand Prix/ }),
  ).toBeVisible();
  await search.fill("atlantis");
  await expect(page.getByText("No stored race matches")).toBeVisible();
});

test("a circuit turns by hand, and says that it is invented", async ({
  page,
}) => {
  await open(page);
  const circuit = page.getByTestId("circuit");
  await expect(page.getByText("Invented circuit.")).toBeVisible();
  const before = Number(await circuit.getAttribute("aria-valuenow"));
  await circuit.focus();
  await page.keyboard.press("ArrowRight");
  await expect
    .poll(async () => Number(await circuit.getAttribute("aria-valuenow")))
    .not.toBe(before);
});

test.describe("with reduced motion", () => {
  test.use({ contextOptions: { reducedMotion: "reduce" } });
  test("a circuit stands still, and no moving car is claimed", async ({
    page,
  }) => {
    await open(page);
    const circuit = page.getByTestId("circuit");
    await expect(circuit).toBeVisible();
    await expect(page.getByText("width not to scale.")).toBeVisible();
    await page.waitForTimeout(1500);
    const first = await circuit.screenshot();
    await page.waitForTimeout(700);
    expect(first.equals(await circuit.screenshot())).toBe(true);
  });

  test("the replay goes from lap to lap", async ({ page }) => {
    await open(page, "replay", "&at=12");
    const scene = page.getByTestId("replay");
    await expect(scene).toBeVisible();
    await expect(page.getByRole("group", { name: "Speed" })).toHaveCount(0);
    const before = await scene.getAttribute("data-clock");
    await page.getByRole("button", { name: "Play", exact: true }).click();
    await page.waitForTimeout(300);
    // Nothing creeps forward: the clock only changes with the lap.
    expect(await scene.getAttribute("data-clock")).toBe(before);
    await expect(
      page.getByRole("heading", { name: "Lap 13 of 50" }),
    ).toBeVisible();
  });
});

test("without WebGL the circuit is drawn, and turns as well", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (
      this: HTMLCanvasElement,
      kind: string,
      ...rest: unknown[]
    ) {
      if (kind.startsWith("webgl")) return null;
      return original.apply(this, [kind, ...rest] as never);
    } as typeof original;
  });
  await open(page);
  const circuit = page.getByTestId("circuit");
  await expect(circuit).toHaveAttribute("data-scene", "drawing");
  await expect(circuit.locator("svg path").first()).toBeVisible();
  const before = await circuit.locator("svg path").first().getAttribute("d");
  await circuit.focus();
  await page.keyboard.press("ArrowRight");
  await expect(circuit.locator("svg path").first()).not.toHaveAttribute(
    "d",
    before!,
  );
  await expect(circuit.locator("canvas")).toHaveCount(0);

  // The replay and the tyres lose nothing either.
  await open(page, "replay", "&at=12");
  const race = page.getByTestId("replay");
  await expect(race).toHaveAttribute("data-scene", "drawing");
  await expect(race.locator("circle")).toHaveCount(20);
  await expect(page.getByTestId("call")).toBeVisible();
  await open(page, "tyres");
  await expect(page.getByTestId("tyres")).toHaveAttribute(
    "data-scene",
    "drawing",
  );
  await expect(page.getByTestId("loss-HARD")).toContainText("slower a lap");
});

test("without photographs every driver still has a card", async ({ page }) => {
  await page.route("**/api/v1/media", (route) => route.abort());
  await open(page);
  const card = page.locator("label", {
    has: page.getByRole("radio", { name: /^S04,/ }),
  });
  await expect(card).toContainText("4");
  await expect(card).toContainText("S04");
  await expect(page.getByTestId("advised")).toBeVisible();
  await expect(page.locator("main img")).toHaveCount(0);
});

test("every photograph is credited, and none is used for the demo", async ({
  page,
}) => {
  const photo = {
    kind: "driver",
    key: "synthetic-driver-4",
    shows: "Somebody",
    small: "/icon.svg",
    large: "/icon.svg",
    author: "An Author",
    licence: "CC BY-SA 4.0",
    licence_url: "https://creativecommons.org/licenses/by-sa/4.0/",
    page: "https://commons.wikimedia.org/wiki/File:Somebody.jpg",
    focus: 0.5,
  };
  await page.route("**/api/v1/media", (route) =>
    route.fulfill({ json: { photos: [photo], missing: 0 } }),
  );
  await page.goto("/credits/");
  await expect(page.getByRole("link", { name: "Somebody" })).toHaveAttribute(
    "href",
    photo.page,
  );
  await expect(page.getByText("An Author")).toBeVisible();
  await expect(page.getByRole("link", { name: "CC BY-SA 4.0" })).toBeVisible();
  await open(page);
  await expect(page.getByTestId("gantt")).toBeVisible();
  await expect(page.locator("main img")).toHaveCount(0);
});

test("an unknown race says what to do", async ({ page }) => {
  await page.goto("/race/?id=2024-nowhere");
  await expect(page.getByRole("alert").first()).toContainText(
    "Pick a race from the list",
  );
});

for (const view of ["home", "credits", "method", ...VIEWS]) {
  test(`${view}: accessible, and fits a phone`, async ({ page }) => {
    if (VIEWS.includes(view)) await open(page, view);
    else await page.goto(view === "home" ? "/" : `/${view}/`);
    await expect(page.getByRole("status")).toHaveCount(0);
    const found = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(
      found.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 120)}`),
    ).toEqual([]);
    await page.setViewportSize({ width: 375, height: 812 });
    await page.waitForTimeout(400);
    const wide = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(wide).toBeLessThanOrEqual(0);
  });
}
