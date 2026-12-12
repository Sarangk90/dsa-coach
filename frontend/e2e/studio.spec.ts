import { expect, test } from "@playwright/test";

test.describe("DSA Coach Unified Socratic Studio", () => {
  test("streaming chat, thinking whisper, visual trace scrubbing, and Predict Next", async ({
    page,
  }) => {
    await page.goto("/");

    // Initial Coach surface & zero-LLM briefing
    await expect(page.getByText("Socratic Study Session")).toBeVisible();
    await expect(page.getByRole("button", { name: "Coach" })).toHaveAttribute(
      "aria-current",
      "page"
    );

    // Theme toggle persists across reload
    await page
      .getByRole("button", { name: /Switch to dark study theme/i })
      .click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page
      .getByRole("button", { name: /Switch to warm paper theme/i })
      .click();

    // Send a message requesting a visual trace
    const composer = page.getByLabel("Message DSA Coach");
    await composer.fill("Please visualize a sliding window trace");
    await composer.press("Enter");

    // Streamed reply + collapsible Thought whisper
    await expect(
      page.getByText(/interactive step-by-step trace/i)
    ).toBeVisible();
    const thoughtBtn = page
      .getByRole("button", { name: /Thought · reasoning/i })
      .first();
    await expect(thoughtBtn).toBeVisible();
    await thoughtBtn.click();
    await expect(
      page.getByText(/emit a 2-step array trace/i)
    ).toBeVisible();

    // Workbench Trace drawer auto-opened with Array Trace
    const traceDrawer = page
      .getByRole("complementary", { name: "Workbench drawer" })
      .getByTestId("visual-trace-drawer");
    await expect(traceDrawer).toBeVisible();
    await expect(traceDrawer.getByText("Sliding Window Trace")).toBeVisible();
    await expect(traceDrawer.getByText("Step 1 / 2")).toBeVisible();

    // Fenced dsviz and Mermaid blocks render directly in the conversational answer.
    const inlineTrace = page.getByTestId("inline-dsviz");
    await expect(inlineTrace.getByText("Inline pointer trace")).toBeVisible();
    await expect(inlineTrace.getByText("Step 1 / 2")).toBeVisible();
    await inlineTrace.getByRole("button", { name: "Next", exact: true }).click();
    await expect(inlineTrace.getByText("Move right pointer")).toBeVisible();
    await expect(page.getByTestId("mermaid-diagram").locator("svg")).toBeVisible();

    // Enable Predict Next and advance -> must pause before revealing Step 2
    await traceDrawer.getByRole("button", { name: "Predict Next", exact: true }).click();
    await traceDrawer.getByRole("button", { name: "Next", exact: true }).click();
    await expect(traceDrawer.getByText("Predict Step 2")).toBeVisible();
    await traceDrawer.getByRole("button", { name: /Reveal Step/i }).click();
    await expect(
      traceDrawer.getByText(/Shrink left pointer past A/i)
    ).toBeVisible();
  });

  test("Progress surface: Pattern Drill, Takeaways, Local Python Runner, Blind Mode, and Cold Verified solve", async ({
    page,
  }) => {
    await page.goto("/");

    // Switch to Progress surface
    await page.getByRole("button", { name: "Progress" }).click();
    await expect(page.getByText("Today's Focus")).toBeVisible();

    // 1. Run 3-minute Pattern Recognition Drill
    await page.getByRole("button", { name: /3-min Pattern Drill/i }).click();
    await expect(page.getByText(/Pattern Recognition Drill · 1\/5/i)).toBeVisible();
    // Pick first choice to verify immediate signal explanation
    const drillButtons = page
      .locator("div.grid button")
      .filter({ hasText: /.+/ });
    await drillButtons.first().click();
    await expect(page.getByRole("button", { name: /Next →/i })).toBeVisible();
    await page.getByRole("button", { name: "Close", exact: true }).click();

    // 2. Switch to Patterns sub-tab, add a takeaway, and open Two Sum in Coach
    await page.getByRole("tab", { name: "Patterns" }).click();
    await expect(page.getByText("Arrays & Hashing")).toBeVisible();
    await expect(page.getByText("1. Understand")).toBeVisible();

    await page.getByRole("button", { name: /Add Takeaway/i }).click();
    await page
      .getByPlaceholder(/Core invariant or mental model/i)
      .fill("Store seen complements in a hash map for O(1) lookup.");
    await page
      .getByPlaceholder(/Common pitfall/i)
      .fill("Avoid reusing the same index twice.");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(
      page.getByText("Store seen complements in a hash map for O(1) lookup.")
    ).toBeVisible();

    // 3. Practice Two Sum -> opens Coach + Code drawer with starter code
    await page.getByRole("button", { name: "Practice Two Sum", exact: true }).click();

    // CodeMirror 6 editor opens
    const editor = page.getByTestId("python-code-editor");
    await expect(editor).toBeVisible();
    await expect(editor).toContainText("def two_sum");

    // 4. Run starter code -> fails curated suite & shows "Debug with Coach"
    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(page.getByText(/0\/5 passed/i)).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Debug with Coach/i })
    ).toBeVisible();

    // 5. Replace editor code with working Python 3 solution and Run -> 5/5 passed!
    const cmContent = editor.locator(".cm-content");
    await cmContent.click();
    await page.keyboard.press("Meta+A");
    await page.keyboard.press("Control+A");
    await page.keyboard.insertText(
      [
        "def two_sum(nums, target):",
        "    seen = {}",
        "    for i, n in enumerate(nums):",
        "        if target - n in seen:",
        "            return [seen[target - n], i]",
        "        seen[n] = i",
        "    return []",
      ].join("\n")
    );

    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(page.getByText(/5\/5 tests passed/i)).toBeVisible();

    // 6. Edit immediately then toggle Blind Mode within debounce window -> edits must NOT be lost!
    await cmContent.click();
    await page.keyboard.press("End");
    await page.keyboard.type("\n# kept across blind toggle");
    await page.getByRole("button", { name: /^Blind$/i }).click();
    await expect(
      page.getByRole("button", { name: /Reveal Pattern/i })
    ).toBeVisible();
    await expect(page.getByText("solutions/two_sum.py")).toBeVisible();
    await expect(editor).toContainText("# kept across blind toggle");

    // 7. Mark Solved (0 hints = Cold Verified) -> check Progress reflects Cold Verified!
    await page.getByRole("button", { name: "Mark Solved" }).click();
    await expect(page.getByText(/Cold Verified/i)).toBeVisible();

    await page.getByRole("button", { name: "Progress" }).click();
    await expect(page.getByText(/1 cold verified/i)).toBeVisible();

    // 8. Matrix sub-tab renders cleanly with active cell
    await page.getByRole("tab", { name: "Matrix" }).click();
    await expect(
      page.getByRole("button", { name: /Two Sum on .*: Solved/i })
    ).toBeVisible();

    // 9. Sessions slide-over drawer opens and lists sessions
    await page.getByRole("button", { name: /Open sessions history/i }).click();
    await expect(
      page.getByRole("dialog", { name: "Coaching sessions" })
    ).toBeVisible();
  });
});
