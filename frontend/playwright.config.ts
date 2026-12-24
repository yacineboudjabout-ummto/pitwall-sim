import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

const port = 8123;
// A fresh data folder, so that the tests see the synthetic demo race and nothing else.
process.env.PITWALL_E2E_DATA ??= mkdtempSync(join(tmpdir(), "pitwall-e2e-"));

export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  expect: { timeout: 60_000 },
  fullyParallel: true,
  workers: 2,
  forbidOnly: Boolean(process.env.CI),
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: "retain-on-failure",
    launchOptions: { executablePath: process.env.PITWALL_CHROMIUM },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `uv run --no-sync pitwall demo --port ${port}`,
    cwd: "..",
    env: { PITWALL_DATA_DIR: process.env.PITWALL_E2E_DATA },
    url: `http://127.0.0.1:${port}/api/v1/health`,
    timeout: 90_000,
    reuseExistingServer: false,
  },
});
