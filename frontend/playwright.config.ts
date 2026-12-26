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

const explainedPort = process.env.E2E_EXPLAINED_PORT || "8766";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  timeout: 45_000,
  use: {
    baseURL:
      process.env.E2E_BASE_URL ||
      `http://127.0.0.1:${process.env.E2E_PORT || "8765"}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    server(process.env.E2E_PORT || "8765"),
    // The same app with the Explained label on, for the explained project.
    server(explainedPort, { E2E_EXPLAINED: "1" }),
  ],
  projects: [
    {
      name: "chromium",
      testIgnore: "explained.spec.ts",
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "explained",
      testMatch: "explained.spec.ts",
      use: {
        ...devices["Desktop Chrome"],
        baseURL: `http://127.0.0.1:${explainedPort}`,
      },
    },
  ],
});
