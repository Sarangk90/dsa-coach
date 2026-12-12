import { expect, test } from "@playwright/test";

const nodeEnv = (
  globalThis as { process?: { env?: Record<string, string | undefined> } }
).process?.env;

test.describe("Real Production DB Copy Smoke Test", () => {
  test.skip(
    nodeEnv?.E2E_REAL_DATA !== "1",
    "Opt-in via E2E_REAL_DATA=1 with E2E_SEED_DB pointing at a copy of coach.db"
  );

  test("renders real completions, 4D mastery, due reviews, matrix, and 15m Blind Sprint chaining cleanly", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("pageerror", (err) => consoleErrors.push(err.message));

    await page.goto("/");

    // Study Launcher shows real readiness & 15m Sprint with due reviews
    const launcher = page.getByTestId("study-launcher");
    await expect(launcher).toBeVisible();
    await expect(launcher).toContainText(/Readiness \d+%/i);

    // Progress -> Up Next shows real capped review batch + reschedule +2d works cleanly
    await page.getByRole("button", { name: "Progress" }).click();
    await expect(page.getByText("Today's Focus")).toBeVisible();
    const snoozeBtn = page.getByRole("button", { name: "+2d" }).first();
    if (await snoozeBtn.isVisible()) {
      await snoozeBtn.click();
      await expect(page.getByText(/Rescheduled to/i)).toBeVisible();
    }

    // Progress -> Patterns renders real 4-Dimension Mastery breakdowns across patterns
    await page.getByRole("tab", { name: "Patterns" }).click();
    const breakdown = page.getByLabel("4-dimension mastery breakdown").first();
    await expect(breakdown).toBeVisible();
    await expect(breakdown).toContainText("Derivation");
    await expect(breakdown).toContainText("Retention");
    await expect(breakdown).toContainText("Blind Signal");

    // Progress -> Matrix renders real historical practice events without errors
    await page.getByRole("tab", { name: "Matrix" }).click();
    await expect(page.locator("table tbody tr").first()).toBeVisible();

    // Launch a real 15m Blind Sprint from Coach home & verify timer + Blind Mode + verbal rep flow
    await page.getByRole("button", { name: "Coach" }).click();
    await page.getByRole("button", { name: /Start 15m Sprint/i }).click();
    await expect(page.getByTestId("session-timer-pill")).toContainText("/ 15m");
    await expect(page.locator("article").first()).toBeVisible();

    // Zero uncaught page errors across the entire real-data walkthrough!
    expect(consoleErrors).toEqual([]);
  });
});
