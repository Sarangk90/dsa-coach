import { expect, test, type Page } from "@playwright/test";

// These tests use the server that has the Explained label on. See playwright.config.ts.

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function say(page: Page, text: string) {
  await expect(button(page, "Stop response")).toHaveCount(0);
  const composer = page.getByLabel("Message DSA Coach");
  await composer.fill(text);
  await composer.press("Enter");
}

/** Start a review session like the app does, and open it. */
async function startReview(page: Page, body: Record<string, unknown>) {
  await page.goto("/");
  const session = await page.evaluate(async (body) => {
    const { csrf_token } = await (await fetch("/api/bootstrap")).json();
    const res = await fetch("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
      body: JSON.stringify({ mode: "reviewing", blind_mode: true, ...body }),
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }, body);
  await page.goto("/?view=coach&session=" + session.id);
  return session.metadata.review_queue as { title: string }[];
}

async function explain(page: Page) {
  const ticks = page.getByTestId("explanation-ticks");
  await expect(ticks).toHaveCount(0);
  await say(page, "My idea: use the sorted letters as a key, because anagrams share it.");
  await expect(ticks).toContainText("Your explanation");
  await expect(ticks.getByText("✓")).toHaveCount(2);
  await expect(ticks.getByText("○")).toHaveCount(2);
  await say(page, "Also: an empty string is its own group, and it is n k log k time.");
  await expect(ticks.getByText("✓")).toHaveCount(4);
}

test("each accepted point adds a tick, and Finish says You understood", async ({ page }) => {
  await page.goto("/?view=progress&tab=patterns");
  await button(page, "Practice Group Anagrams").click();
  await button(page, "Start Session").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def group_anagrams");
  await explain(page);
  await page.reload();
  await expect(page.getByTestId("explanation-ticks").getByText("✓")).toHaveCount(4);
  await button(page, "Finish").click();
  const card = page.getByTestId("result-card");
  await expect(card).toContainText("You understood Group Anagrams!");
  await expect(card).toContainText("Explained why it works");
  await expect(card).toContainText("Next, implement it in the editor.");
  await expect(page.getByTestId("explanation-ticks")).toHaveCount(0);
  // On a phone-sized screen, the card must not push the editor's buttons away.
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(card).toBeInViewport();
  await expect(button(page, "Finish")).toBeInViewport({ ratio: 1 });
});

test("a review that the coach finishes shows the card", async ({ page }) => {
  await startReview(page, { quest_id: "arrays_hashing_two_sum" });
  await explain(page);
  await say(page, "Record my recall of arrays_hashing_two_sum");
  await expect(page.getByTestId("result-card")).toContainText("You understood Two Sum!");
});

test("the warm-up starts after a review was moved with +2d", async ({ page }) => {
  await page.goto("/");
  await expect(button(page, "Start warm-up")).toBeVisible();
  await page.getByRole("button", { name: /^Progress/ }).click();
  const moved = page.waitForResponse((r) => r.url().endsWith("/reschedule"));
  await page.getByRole("button", { name: "+2d" }).first().click();
  await moved;
  await button(page, "Coach").click();
  await expect(page.getByText("2 questions")).toBeVisible();
  await button(page, "Start warm-up").click();
  await expect(page.getByText(/Let's review /)).toBeVisible();
  await expect(page.getByText(/suggestions changed/)).toHaveCount(0);
});

test("Continue opens the next question, and a new problem after the last one", async ({ page }) => {
  const queue = await startReview(page, { launch: "full" });
  expect(queue.length).toBeGreaterThan(1);
  const card = page.getByTestId("result-card");
  for (const [i, item] of queue.entries()) {
    if (i) await expect(page.getByText("Let’s review " + item.title + ".")).toBeVisible();
    await say(page, "Mark as missed");
    await expect(card).toContainText("You found something worth practising.");
    await button(page, "Continue").click();
    await expect(card).toHaveCount(0);
  }
  // The warm-up has ended, so the last Continue opens a new problem.
  await expect(page.getByTestId("python-code-editor")).toBeVisible();
  await expect(page.getByText(/has ended|unavailable|Reload/)).toHaveCount(0);
});

test("Progress offers the explanation and names what to practise next", async ({ page }) => {
  await page.route("**/api/dashboard?*", async (route) => {
    const data = await (await route.fetch()).json();
    data.stats.earlier_solves = 117;
    data.stats.alone_after_help = 3;
    await route.fulfill({ json: data });
  });
  await page.route("**/api/patterns?*", async (route) => {
    const data = await (await route.fetch()).json();
    Object.assign(data.patterns[0], {
      explained: 2,
      practise_next: "You often leave out the edge cases. Practise that next.",
    });
    await route.fulfill({ json: data });
  });
  await page.goto("/?view=progress&tab=patterns");
  await expect(page.getByTestId("explained-stat")).toHaveText(/^\d+\s*Explained$/);
  await expect(page.getByText("Each one moves up when you explain it or code it again on your own.")).toBeVisible();
  await expect(page.getByTestId("alone-after-help")).toHaveText(
    "3 problems that you learned with the coach, you now do alone."
  );
  await expect(page.getByTestId("pattern-counts").first()).toContainText("2 explained");
  await expect(page.getByTestId("practise-next")).toHaveText(
    "You often leave out the edge cases. Practise that next."
  );
  await expect(
    page.getByTitle("Your earlier solve is kept. Explain it or code it again to move it up.").first()
  ).toBeVisible();
});

test("a learner who is stuck from the start can move the question to tomorrow", async ({ page }) => {
  await startReview(page, { quest_id: "arrays_hashing_two_sum" });
  await say(page, "I am stuck");
  const prompt = page.getByTestId("miss-suggestion");
  await expect(prompt).toContainText("Revisit this tomorrow?");
  await expect(prompt).not.toContainText(/hashing|arrays_/i);
  await button(page, "Yes, tomorrow").click();
  await expect(page.getByTestId("result-card")).toContainText("You found something worth practising.");
  await expect(prompt).toHaveCount(0);
});
