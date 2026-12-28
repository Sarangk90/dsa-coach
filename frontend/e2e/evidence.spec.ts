import { expect, test, type Page } from "@playwright/test";

const GROUP_ANAGRAMS = [
  "def group_anagrams(strs):",
  "    groups = {}",
  "    for s in strs:",
  "        groups.setdefault(''.join(sorted(s)), []).append(s)",
  "    return list(groups.values())",
].join("\n");
const PRODUCTS = [
  "def product_except_self(nums):",
  "    out = [1] * len(nums)",
  "    left = right = 1",
  "    for i in range(len(nums)):",
  "        out[i] *= left",
  "        left *= nums[i]",
  "        out[-1 - i] *= right",
  "        right *= nums[-1 - i]",
  "    return out",
].join("\n");
const TOP_K = [
  "from collections import Counter",
  "def top_k_frequent(nums, k):",
  "    return [n for n, _ in Counter(nums).most_common(k)]",
].join("\n");

/** Call the API like the app does, to prepare a test. */
async function call(page: Page, path: string, body: unknown) {
  return page.evaluate(
    async ([path, body]) => {
      const { csrf_token } = await (await fetch("/api/bootstrap")).json();
      const res = await fetch(path as string, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(path + " " + res.status + " " + (await res.text()));
      return res.json();
    },
    [path, body] as const
  );
}

async function solve(page: Page, quest_id: string, code: string) {
  const attempt = await call(page, "/api/attempts", { quest_id });
  await call(page, "/api/solutions/" + quest_id + "/run", { code, attempt_id: attempt.id });
  const res = await call(page, "/api/attempts/" + attempt.id + "/finish", {
    outcome: "progressed",
  });
  expect(res.credit).toBe("coded");
}

async function startReview(page: Page, quest_id: string) {
  const session = await call(page, "/api/sessions", {
    mode: "reviewing",
    quest_id,
    blind_mode: true,
  });
  await page.goto("/?view=coach&session=" + session.id);
  await expect(page.getByRole("button", { name: /Review details/ })).toBeVisible();
  await page.getByRole("button", { name: "Workbench", exact: true }).click();
  await expect(page.getByTestId("python-code-editor")).toBeVisible();
}

async function type(page: Page, code: string) {
  await page.getByTestId("python-code-editor").locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.insertText(code);
}

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function openPatterns(page: Page) {
  await button(page, "Progress").click();
  await page.getByRole("tab", { name: "Patterns" }).click();
}

const row = (page: Page, title: string) => page.getByTestId("problem-row").filter({ hasText: title });

test("Finish asks for work first, then saves a passing run as Coded", async ({ page }) => {
  await page.goto("/");
  await openPatterns(page);
  await button(page, "Practice Group Anagrams").click();
  await button(page, "Start Session").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def group_anagrams");
  await expect(page.getByLabel("Hints used")).toHaveCount(0);
  await expect(button(page, "Show me the solution")).toBeVisible();
  await expect(button(page, "I solved it somewhere else")).toBeVisible();

  await button(page, "Finish").click();
  await expect(page.getByTestId("rep-closure-banner")).toContainText("Nothing to save yet");

  const card = page.getByTestId("result-card");
  await type(page, "def group_anagrams(strs):\n    return []");
  await button(page, "Run").click();
  await expect(page.getByText(/0\/\d+ passed/)).toBeVisible();
  await button(page, "Finish").click();
  await expect(card).toContainText("Good progress on Group Anagrams.");
  await expect(page.getByTestId("rep-closure-banner")).toHaveCount(0);
  await button(page, "Keep going").click();
  await expect(card).toHaveCount(0);

  await type(page, GROUP_ANAGRAMS);
  await button(page, "Run").click();
  await expect(page.getByText(/(\d+)\/\1 tests passed/)).toBeVisible();
  await button(page, "Finish").click();
  await expect(card).toContainText("You solved Group Anagrams on your own!");
  await expect(card).toContainText("Passed all the tests");
  // A second click must not look like the solve was lost.
  const again = page.waitForResponse((r) => r.url().endsWith("/finish"));
  await button(page, "Finish").click();
  expect((await (await again).json()).status).toBe("recorded");
  await expect(card).toContainText("You solved Group Anagrams on your own!");
  await expect(page.getByTestId("rep-closure-banner")).toHaveCount(0);
  await button(page, "Done for today").click();
  await expect(page.getByTestId("proactive-opening")).toBeVisible();
  await expect(card).toHaveCount(0);

  await openPatterns(page);
  await expect(row(page, "Group Anagrams")).toContainText("Coded");
});

test("Show me the solution records it first, then asks the coach", async ({ page }) => {
  await page.goto("/");
  await openPatterns(page);
  await button(page, "Practice Rotate Image").click();
  await button(page, "Start Session").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def rotate");
  const recorded = page.waitForResponse((r) => /attempts\/[^/]+\/solution$/.test(r.url()));
  await button(page, "Show me the solution").click();
  expect((await (await recorded).json()).solution_shown_today).toBe(true);
  await expect(page.getByText("Show me the solution.", { exact: true })).toBeVisible();
  // Exposure alone earns nothing.
  await expect(page.getByText(/what invariant/i).last()).toBeVisible();
  await button(page, "Finish").click();
  await expect(page.getByTestId("rep-closure-banner")).toContainText("Nothing to save yet");
});

test("a blind review hides the pattern, keeps the last run, and a miss shows the same day", async ({
  page,
  context,
}) => {
  await page.goto("/");
  await solve(page, "arrays_hashing_product_of_array_except_self", PRODUCTS);
  await startReview(page, "arrays_hashing_product_of_array_except_self");
  for (const name of ["Finish", "Shaky (+2d)", "I know this", "Miss"])
    await expect(button(page, name)).toBeEnabled();
  await type(page, PRODUCTS + "\n# my last run");
  await button(page, "Run").click();
  await expect(page.getByText(/\d+\/\d+ tests passed/)).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/Arrays (& )?Hashing|arrays_hashing/i);

  const tab = await context.newPage();
  await tab.goto(page.url());
  await expect(tab.getByRole("button", { name: /Review details/ })).toBeVisible();
  await button(tab, "Workbench").click();
  await expect(tab.getByTestId("python-code-editor")).toContainText("# my last run");
  await tab.close();

  await button(page, "Miss").click();
  await expect(page.getByTestId("result-card")).toContainText(
    "You found something worth practising."
  );
  await openPatterns(page);
  const problem = row(page, "Product of Array Except Self");
  await expect(problem).toContainText("Needs a refresh");
  await expect(problem).toContainText("Coded");
});

test("Workbench waits for the session, so a click is not lost", async ({ page }) => {
  await page.goto("/");
  const { id } = await call(page, "/api/sessions", {
    mode: "reviewing",
    quest_id: "arrays_hashing_subarray_sum_equals_k",
    blind_mode: true,
  });
  let load = () => {};
  const held = new Promise<void>((resolve) => (load = resolve));
  await page.route("**/api/sessions/" + id + "/messages", async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/?view=coach&session=" + id);
  await expect(button(page, "Workbench")).toBeDisabled();
  load();
  await button(page, "Workbench").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def subarray_sum");
});

test("I know this plans a check and claims nothing", async ({ page }) => {
  await page.goto("/");
  await startReview(page, "arrays_hashing_subarray_sum_equals_k");
  await button(page, "I know this").click();
  await expect(page.getByTestId("rep-closure-banner")).toContainText("Noted.");
  await page.getByRole("button", { name: /Review details/ }).click();
  await expect(page.getByRole("dialog", { name: "Review details" })).toContainText(
    "We'll check it in 2 days"
  );
});

test("the header counts every solve, whatever track is selected", async ({ page }) => {
  await page.route("**/api/dashboard?*", async (route) => {
    const data = await (await route.fetch()).json();
    data.stats.total_solved = 117;
    data.stats.earlier_solves = 117;
    data.stats.completed = data.source === "neetcode_150" ? 26 : 91;
    await route.fulfill({ json: data });
  });
  await page.goto("/?view=progress");
  const total = page.getByTestId("ever-learned-stat");
  const track = page.getByTestId("track-stat");
  await expect(total).toContainText("117");
  await expect(track).toContainText("91 of");
  await page.getByLabel("Curriculum track").selectOption("neetcode_150");
  await expect(track).toContainText("26 of");
  await expect(total).toContainText("117");

  const note = page.getByText(/Your 117 earlier solves are kept/);
  await expect(note).toBeVisible();
  await button(page, "OK").click();
  await expect(note).toHaveCount(0);
  await page.reload();
  await expect(total).toContainText("117");
  await expect(note).toHaveCount(0);
});

test("a tab left open overnight opens the attempt again before the first edit", async ({ page }) => {
  await page.clock.install();
  await page.goto("/");
  await openPatterns(page);
  await button(page, "Practice Rotate Image").click();
  await button(page, "Start Session").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def ");
  const opened: string[] = [];
  page.on("request", (r) => {
    if (/\/api\/(attempts|solutions\/[^/]+)$/.test(r.url()) && r.method() !== "GET")
      opened.push(r.method());
  });
  await type(page, "# today");
  await expect.poll(async () => (await page.clock.runFor(700), opened)).toEqual(["PUT"]);
  await page.clock.fastForward("24:00:00");
  await type(page, "# tomorrow");
  await expect.poll(async () => (await page.clock.runFor(700), opened)).toEqual(["PUT", "POST", "PUT"]);
});

test("Blank Slate work in practice comes back after a reload", async ({ page }) => {
  await page.goto("/");
  await openPatterns(page);
  await button(page, "Practice Top K Frequent Elements").click();
  await button(page, "Start Session").click();
  const editor = page.getByTestId("python-code-editor");
  await expect(editor).toContainText("def ");
  await type(page, "def top_k_frequent(nums, k):\n    return nums  # my saved file");
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await page.reload();
  await expect(editor).toContainText("# my saved file");
  await button(page, "Blank Slate").click();
  await type(page, "def top_k_frequent(nums, k):\n    return nums[:k]  # from memory");
  const ran = page.waitForResponse((r) => r.url().endsWith("/run"));
  await button(page, "Run").click();
  expect((await (await ran).json()).evidence).toBe("saved");
  await page.reload();
  await expect(editor).toContainText("# from memory");

  // Changes after the last run stay too: after Finish, and after "Done for today".
  await type(page, "def top_k_frequent(nums, k):\n    return nums[k:]  # not run yet");
  await button(page, "Finish").click();
  await button(page, "Done for today").click();
  await expect(page.getByTestId("proactive-opening")).toBeVisible();
  await openPatterns(page);
  await button(page, "Practice Top K Frequent Elements").click();
  await button(page, "Start Session").click();
  await expect(editor).toContainText("# not run yet");
  await button(page, "View Saved").click();
  await expect(editor).toContainText("# my saved file");
});

test("on a small screen the card shows inside the editor", async ({ page }) => {
  await page.goto("/");
  await startReview(page, "arrays_hashing_subarray_sum_equals_k");
  await page.setViewportSize({ width: 375, height: 812 });
  await button(page, "Miss").click();
  const card = page.getByTestId("result-card");
  await expect(card).toBeInViewport();
  for (const each of await card.getByRole("button").all())
    expect((await each.boundingBox())!.height).toBeGreaterThanOrEqual(44);
});

test("the coach asks before a problem is marked as missed", async ({ page }) => {
  const title = "Rotate Image";
  const composer = page.getByLabel("Message DSA Coach");
  const prompt = page.getByTestId("miss-suggestion");
  const getStuck = async () => {
    await composer.fill("I am stuck");
    await composer.press("Enter");
    await expect(prompt).toContainText("Revisit this tomorrow? You were stuck on the edge cases.");
  };
  await page.goto("/");
  await openPatterns(page);
  const before = await row(page, title).textContent();
  await button(page, "Practice " + title).click();
  await button(page, "Start Session").click();
  const editor = page.getByTestId("python-code-editor");
  await expect(editor).toBeVisible();

  await getStuck();
  await button(page, "Keep trying").click();
  await expect(prompt).toHaveCount(0);
  await openPatterns(page);
  expect(await row(page, title).textContent()).toBe(before);
  await button(page, "Coach").click();

  // The question is old as soon as the learner goes on.
  await getStuck();
  await composer.fill("Wait, I have an idea");
  await composer.press("Enter");
  await expect(page.getByText(/what invariant/i).last()).toBeVisible();
  await expect(button(page, "Stop response")).toHaveCount(0);
  await expect(prompt).toHaveCount(0);

  await getStuck();
  await button(page, "Yes, tomorrow").click();
  await expect(page.getByTestId("result-card")).toContainText(
    "You found something worth practising."
  );
  await expect(prompt).toHaveCount(0);

  // The next run belongs to a new attempt.
  await type(page, "def rotate(matrix):\n    return 0");
  const ran = page.waitForResponse((r) => r.url().endsWith("/run"));
  await button(page, "Run").click();
  expect((await (await ran).json()).evidence).toBe("saved");
  await expect(page.getByText("This run was not saved")).toHaveCount(0);
  await openPatterns(page);
  await expect(row(page, title)).toContainText("Needs a refresh");
});

test("a pattern row shows counts, and the percentage only when it is open", async ({ page }) => {
  await page.goto("/?view=progress&tab=patterns");
  const pattern = (name: string) =>
    page.locator("section").filter({ has: page.getByRole("button", { name: new RegExp("^" + name) }) });
  const graphs = pattern("Graphs").last();
  await expect(graphs.getByTestId("pattern-counts")).toHaveText(
    /^\d+ of \d+ explored · \d+ of \d+ implemented$/
  );
  await expect(graphs).not.toContainText("%");
  await graphs.getByRole("button", { name: /^Graphs/ }).click();
  await expect(graphs.getByTestId("pattern-score")).toContainText("%");
  await expect(page.getByTestId("explained-stat")).toHaveCount(0);

  await page.getByLabel("Curriculum track").selectOption("neetcode_150");
  await expect(pattern("Greedy").last().getByTestId("pattern-counts")).toHaveText(
    /^\d+ of \d+ explored$/
  );
});

test("a passing run closes the question about a miss", async ({ page }) => {
  await page.goto("/");
  await openPatterns(page);
  await button(page, "Practice Top K Frequent Elements").click();
  await button(page, "Start Session").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def top_k_frequent");
  const prompt = page.getByTestId("miss-suggestion");
  await page.getByLabel("Message DSA Coach").fill("I am stuck");
  await page.getByLabel("Message DSA Coach").press("Enter");
  await expect(prompt).toBeVisible();
  await type(page, TOP_K);
  await button(page, "Run").click();
  await expect(page.getByText(/(\d+)\/\1 tests passed/)).toBeVisible();
  await expect(prompt).toHaveCount(0);
});

test("on a very small phone the card leaves Run and Finish on the screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto("/?view=progress&tab=patterns");
  await button(page, "Practice Top K Frequent Elements").click();
  await button(page, "Start Session").click();
  await expect(page.getByTestId("python-code-editor")).toContainText("def top_k_frequent");
  await type(page, "def top_k_frequent(nums, k):\n    return [0]");
  await button(page, "Run").click();
  await expect(page.getByText(/\d+\/\d+ passed/)).toBeVisible();
  await button(page, "Finish").click();
  await expect(page.getByTestId("result-card")).toBeInViewport();
  for (const name of ["Run", "Finish"])
    await expect(button(page, name)).toBeInViewport({ ratio: 1 });
});
