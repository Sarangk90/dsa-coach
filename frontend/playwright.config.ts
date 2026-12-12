import { defineConfig, devices } from "@playwright/test";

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
  webServer: {
    command: "uv run python ../scripts/e2e_server.py",
    url: `http://127.0.0.1:${process.env.E2E_PORT || "8765"}/api/bootstrap`,
    reuseExistingServer: !process.env.CI && !process.env.E2E_SEED_DB,
    timeout: 30_000,
    env: {
      E2E_PORT: process.env.E2E_PORT || "8765",
      ...(process.env.E2E_SEED_DB
        ? { E2E_SEED_DB: process.env.E2E_SEED_DB }
        : {}),
    },
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
