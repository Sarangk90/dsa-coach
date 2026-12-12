import { expect, test } from "@playwright/test";

const nodeEnv = (
  globalThis as { process?: { env?: Record<string, string | undefined> } }
).process?.env;

test.describe("Real Production DB Copy Smoke Test", () => {
  test.skip(
    nodeEnv?.E2E_REAL_DATA !== "1",
    "Opt-in via E2E_REAL_DATA=1 with E2E_SEED_DB pointing at a copy of coach.db"
  );

  test("renders real decay-adjusted readiness, rusty pattern warm-up, Memory Health bar, and 4D mastery cleanly", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("pageerror", (err) => consoleErrors.push(err.message));

    await page.goto("/");

    // Proactive Turn-1 Coach opening greets user with rusty pattern warm-up (titles only)
    const opening = page.getByTestId("proactive-opening");
    await expect(opening).toBeVisible();
    await expect(opening).toContainText(/Fresh Today \d+%/i);
    await expect(opening).toContainText(/Ever Learned \d+\/\d+/i);
    await expect(opening).toContainText(/rusty/i);

    // Progress -> Overview shows honest Memory Health bar + Pattern Refresh + 7-Day Decay Forecast
    await page.getByRole("button", { name: "Progress" }).click();
    await expect(page.getByTestId("memory-health-bar")).toBeVisible();
    await expect(page.getByText(/7-Day Decay Forecast/i)).toBeVisible();

    const snoozeBtn = page.getByRole("button", { name: "+2d" }).first();
    if (await snoozeBtn.isVisible()) {
      await snoozeBtn.click();
      await expect(page.getByText(/Rescheduled to/i)).toBeVisible();
    }

    // Progress -> Patterns renders unified 4-Dimension Mastery + Fresh/Fading/Rusty badges
    await page.getByRole("tab", { name: "Patterns" }).click();
    const breakdown = page.getByLabel("4-dimension mastery breakdown").first();
    await expect(breakdown).toBeVisible();
    await expect(breakdown).toContainText("Derivation");
    await expect(breakdown).toContainText("Retention");
    await expect(breakdown).toContainText("Blind Signal");

    // Progress -> Matrix renders real historical practice events without errors
    await page.getByRole("tab", { name: "Matrix" }).click();
    await expect(page.locator("table tbody tr").first()).toBeVisible();

    // Return to Coach and start today's review cleanly (verbal-first, no forced Code Drawer!)
    await page.getByRole("button", { name: "Coach" }).click();
    await page.getByRole("button", { name: /Start 3-item review/i }).click();
    await expect(page.locator("article").first()).toBeVisible();

    // Zero uncaught page errors across the entire real-data walkthrough!
    expect(consoleErrors).toEqual([]);
  });
});
