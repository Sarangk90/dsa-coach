import { defineConfig, devices } from "@playwright/test";

/** One app on its own port, with its own temporary database. */
const server = (port: string, env: Record<string, string> = {}) => ({
  command: "uv run python ../scripts/e2e_server.py",
  url: `http://127.0.0.1:${port}/api/bootstrap`,
  reuseExistingServer: !process.env.CI && !process.env.E2E_SEED_DB,
  timeout: 30_000,
  env: {
    E2E_PORT: port,
    ...(process.env.E2E_SEED_DB ? { E2E_SEED_DB: process.env.E2E_SEED_DB } : {}),
    ...env,
  },
});

// Each file has its own app and database, so the order of the files does not matter.
// Each one takes the next port. Okta Verify uses 8769, so stay away from it.
const FILES = ["appearance", "evidence", "home", "studio", "explained", "phone"];
const REAL_DATA = process.env.E2E_REAL_DATA === "1";
const suites = (REAL_DATA ? ["real_data_smoke"] : FILES).map((name, i) => ({
  name,
  port: String(Number(process.env.E2E_PORT || "8865") + i),
}));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  timeout: 45_000,
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    // The explained and phone suites use the same app with the Explained label on.
    ...suites.map(({ name, port }) =>
      server(port, name === "explained" || name === "phone" ? { E2E_EXPLAINED: "1" } : {})
    ),
  ],
  projects: suites.map(({ name, port }) => ({
    name,
    testMatch: `${name}.spec.ts`,
    use: {
      ...devices["Desktop Chrome"],
      baseURL: process.env.E2E_BASE_URL || `http://127.0.0.1:${port}`,
    },
  })),
});
