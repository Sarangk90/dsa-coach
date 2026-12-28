import { devices, expect, test, type Page } from "@playwright/test";

// The page is open on the owner's phone, through Tailscale Serve.
const { defaultBrowserType: _, ...iPhone } = devices["iPhone 13"];
test.use({
  ...iPhone,
  extraHTTPHeaders: {
    "X-Forwarded-For": "100.64.0.2",
    "X-Forwarded-Proto": "https",
    "Tailscale-User-Login": "owner@example.com",
  },
});

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

test("on a phone you read, explain and finish, but do not run code", async ({ page }, info) => {
  await page.goto("/?view=progress&tab=patterns");
  await button(page, "Practice Group Anagrams").click();
  await button(page, "Start Session").click();
  const editor = page.getByTestId("python-code-editor");
  await expect(editor).toContainText("def group_anagrams");
  await expect(page.getByTestId("problem-statement-panel")).toBeVisible();
  await expect(page.getByLabel("Python solution editor")).toHaveAttribute(
    "contenteditable",
    "false"
  );
  await expect(page.getByText("Reading only here. Code on your computer.")).toBeInViewport();
  for (const name of ["Run", "Run & visualize", "Load starter", "Blank Slate"])
    await expect(button(page, name)).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("problem.png") });

  await button(page, "Explain it to the coach").tap();
  const composer = page.getByLabel("Message DSA Coach");
  const ticks = page.getByTestId("explanation-ticks");
  await composer.fill("My idea: use the sorted letters as a key, because anagrams share it.");
  expect(await composer.evaluate((el) => getComputedStyle(el).fontSize)).toBe("16px");
  await page.getByRole("button", { name: /^send/i }).tap();
  await expect(ticks.getByText("✓")).toHaveCount(2);
  await composer.fill("Also: an empty string is its own group, and it is n k log k time.");
  await page.getByRole("button", { name: /^send/i }).tap();
  await expect(ticks.getByText("✓")).toHaveCount(4);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(wide).toBeLessThanOrEqual(0);
  await page.screenshot({ path: info.outputPath("chat.png") });

  await button(page, "More actions").tap();
  await button(page, "Workbench").tap();
  await button(page, "Finish").tap();
  await expect(page.getByTestId("result-card")).toContainText("You understood Group Anagrams!");
  await page.screenshot({ path: info.outputPath("result.png") });
});
