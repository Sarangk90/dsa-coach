import { readdirSync } from "node:fs";
import { defineConfig, devices } from "@playwright/test";

const EXPLAINED = "explained.spec.ts";
// Each spec file takes the next port. Okta Verify uses 8769, so stay away from it.
const firstPort = Number(process.env.E2E_PORT || "8865");

/**
 * The app has one learner, so a spec file changes what the others see: open
 * attempts, the last session, the next problem. The files run in parallel, so
 * each file gets its own app, with its own port and temporary database.
 */
const specs = readdirSync(new URL("./e2e", import.meta.url))
  .filter((file) => file.endsWith(".spec.ts"))
  .sort()
  .map((file, i) => ({ file, port: String(firstPort + i) }));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  timeout: 45_000,
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: specs.map(({ file, port }) => ({
    command: "uv run python ../scripts/e2e_server.py",
    url: `http://127.0.0.1:${port}/api/bootstrap`,
    reuseExistingServer: !process.env.CI && !process.env.E2E_SEED_DB,
    timeout: 30_000,
    env: {
      E2E_PORT: port,
      ...(process.env.E2E_SEED_DB ? { E2E_SEED_DB: process.env.E2E_SEED_DB } : {}),
      // The same app with the Explained label on.
      ...(file === EXPLAINED ? { E2E_EXPLAINED: "1" } : {}),
    },
  })),
  projects: specs.map(({ file, port }) => ({
    name: file.replace(".spec.ts", ""),
    testMatch: file,
    use: {
      ...devices["Desktop Chrome"],
      baseURL:
        (file !== EXPLAINED && process.env.E2E_BASE_URL) || `http://127.0.0.1:${port}`,
    },
  })),
});
