import { expect, test } from "@playwright/test";

test.describe("DSA Coach Unified Socratic Studio", () => {
  test("proactive Coach opening, streaming chat, inline Q&A widget, visual traces, and Predict Next", async ({
    page,
  }) => {
    await page.goto("/");

    // Proactive Coach opening speaks first as Turn 1 (zero time-slot tab chrome)
    await expect(page.getByTestId("proactive-opening")).toBeVisible();
    await expect(page.getByRole("button", { name: "Coach" })).toHaveAttribute(
      "aria-current",
      "page"
    );

    // Theme toggle persists across reload
    await page.getByRole("button", { name: /Switch to dark theme/i }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.getByRole("button", { name: /Switch to light theme/i }).click();

    // Send a message requesting an inline Q&A quick check
    const composer = page.getByLabel("Message DSA Coach");
    await composer.fill("Quiz me on pattern recognition");
    await composer.press("Enter");

    const qnaCard = page.getByTestId("inline-qna-card");
    await expect(qnaCard).toBeVisible();
    await qnaCard.getByRole("button", { name: /Sliding Window/i }).click();
    await expect(qnaCard.getByText("Answered")).toBeVisible();
    // Clicking the Q&A choice sends the answer cleanly to Coach and keeps session in URL
    await expect(page.url()).toContain("session=");
    await expect(page.getByText(/what invariant/i)).toBeVisible();

    // Browser reload restores the exact active session cleanly!
    await page.reload();
    await expect(page.getByText(/Quiz me on pattern recognition/i)).toBeVisible();

    // Request a visual trace in the same session
    await composer.fill("Please visualize a sliding window trace");
    await composer.press("Enter");

    await expect(page.getByText(/interactive step-by-step trace/i)).toBeVisible();
    const thoughtBtn = page.getByRole("button", { name: /Thought · reasoning/i }).last();
    await expect(thoughtBtn).toBeVisible();
    await thoughtBtn.click();
    await expect(page.getByText(/emit a 2-step array trace/i)).toBeVisible();

    // Workbench Trace drawer auto-opened with Array Trace
    const traceDrawer = page
      .getByRole("complementary", { name: "Workbench drawer" })
      .getByTestId("visual-trace-drawer");
    await expect(traceDrawer).toBeVisible();
    await expect(traceDrawer.getByText("Sliding Window Trace")).toBeVisible();
    await expect(traceDrawer.getByText("Step 1 / 2")).toBeVisible();

    // Inline dsviz + Mermaid render cleanly
    const inlineTrace = page.getByTestId("inline-dsviz");
    await expect(inlineTrace.getByText("Inline pointer trace")).toBeVisible();
    await inlineTrace.getByRole("button", { name: "Next", exact: true }).click();
    await expect(inlineTrace.getByText("Move right pointer")).toBeVisible();
    await expect(page.getByTestId("mermaid-diagram").locator("svg")).toBeVisible();

    // Predict Next pauses before Step 2
    await traceDrawer.getByRole("button", { name: "Predict Next", exact: true }).click();
    await traceDrawer.getByRole("button", { name: "Next", exact: true }).click();
    await expect(traceDrawer.getByText("Predict Step 2")).toBeVisible();
    await expect(traceDrawer.getByText("Expand right pointer to cover ABC")).toBeVisible();
    await expect(traceDrawer).not.toContainText("Dropping index 0");
    await expect(traceDrawer.getByRole("slider")).toBeDisabled();
    await traceDrawer.getByRole("button", { name: /Reveal Step/i }).click();
    await expect(traceDrawer.getByText(/Shrink left pointer past A/i)).toBeVisible();
  });

  test("Progress Overview, Pattern Drill persistence, Takeaways, Local Python Runner, Blind Mode, and Cold Verified solve", async ({
    page,
  }) => {
    await page.goto("/");

    // Switch to Progress -> Overview
    await page.getByRole("button", { name: "Progress" }).click();
    await expect(page.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    await expect(page.getByTestId("fresh-today-stat")).toBeVisible();
    await expect(page.getByTestId("ever-learned-stat")).toBeVisible();

    // 1. Run 3-minute Pattern Recognition Drill (persists to DB!)
    await page.getByRole("button", { name: /3-min Pattern Drill/i }).click();
    await expect(page.getByText(/Pattern Recognition Drill · 1\/5/i)).toBeVisible();
    const drillButtons = page
      .getByTestId("pattern-drill-card")
      .locator("div.grid button")
      .filter({ hasText: /.+/ });
    await drillButtons.first().click();
    await expect(page.getByRole("button", { name: /Next →/i })).toBeVisible();
    await page.getByRole("button", { name: "Close", exact: true }).click();

    // 2. Switch to Patterns sub-tab -> unified 4D mastery breakdown (no duplicate ladder)
    await page.getByRole("tab", { name: "Patterns" }).click();
    await expect(page.getByText("Arrays & Hashing")).toBeVisible();
    const breakdown = page.getByLabel("4-dimension mastery breakdown").first();
    await expect(breakdown).toBeVisible();
    await expect(breakdown).toContainText("Derivation");
    await expect(breakdown).toContainText("Retention");
    await expect(breakdown).toContainText("Pattern recognition");
    await expect(breakdown).toContainText("Concepts");
    await expect(page.getByText("1. Understand")).not.toBeVisible();

    await page.getByRole("button", { name: /Add Takeaway/i }).click();
    await page
      .getByPlaceholder(/Core invariant or mental model/i)
      .fill("Store seen complements in a hash map for O(1) lookup.");
    await page.getByPlaceholder(/Common pitfall/i).fill("Avoid reusing the same index twice.");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(
      page.getByText("Store seen complements in a hash map for O(1) lookup.")
    ).toBeVisible();

    // 3. Practice Two Sum -> asks for confirmation first! Cancel keeps us on Progress (zero new thread),
    //    then confirming opens Coach + Code drawer with starter code.
    await page.getByRole("button", { name: "Practice Two Sum", exact: true }).click();
    const confirmDialog = page.getByTestId("confirm-session-dialog");
    await expect(confirmDialog).toBeVisible();
    await expect(confirmDialog).toContainText("Two Sum");
    await confirmDialog.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(confirmDialog).not.toBeVisible();
    // Still on Progress -> Patterns (no accidental session created)
    await expect(page.getByRole("tab", { name: "Patterns" })).toHaveAttribute(
      "aria-selected",
      "true"
    );

    await page.getByRole("button", { name: "Practice Two Sum", exact: true }).click();
    await expect(confirmDialog).toBeVisible();
    await confirmDialog.getByRole("button", { name: "Start Session", exact: true }).click();
    const editor = page.getByTestId("python-code-editor");
    await expect(editor).toBeVisible();
    await expect(editor).toContainText("def two_sum");

    // 4. Run starter code -> fails curated suite & shows "Debug with Coach"
    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(page.getByText(/0\/5 passed/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Debug with Coach/i })).toBeVisible();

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

    // 6. Edit immediately then toggle Blind Mode -> edits must NOT be lost!
    await cmContent.click();
    await page.keyboard.press("End");
    await page.keyboard.type("\n# kept across blind toggle");
    await page.getByRole("button", { name: /^Blind$/i }).click();
    await expect(page.getByRole("button", { name: /Reveal Pattern/i })).toBeVisible();
    await expect(page.getByText("solutions/two_sum.py")).toBeVisible();
    await expect(editor).toContainText("# kept across blind toggle");

    // 7. Mark Solved (0 hints = Cold Verified) -> Progress shows Memory Health bar & Fresh Today!
    await page.getByRole("button", { name: "Mark Solved" }).click();
    const closure = page.getByTestId("rep-closure-banner");
    await expect(closure).toBeVisible();
    await expect(closure).toContainText(/No hints reported/i);

    await page.getByRole("button", { name: "Progress" }).click();
    await page.getByRole("tab", { name: "Overview" }).click();
    await expect(page.getByTestId("memory-health-bar")).toBeVisible();
    await expect(page.getByTestId("ever-learned-stat")).toContainText("1/");

    // 8. Matrix sub-tab renders cleanly with active cell
    await page.getByRole("tab", { name: "Matrix" }).click();
    await expect(page.getByRole("button", { name: /Two Sum on .*: Solved/i })).toBeVisible();

    // 9. Sessions slide-over drawer opens and lists non-empty sessions cleanly
    await page.getByRole("button", { name: /Open sessions history/i }).click();
    await expect(page.getByRole("dialog", { name: "Coaching sessions" })).toBeVisible();
    await page.keyboard.press("Escape");

    // 10. Switch back to Coach, start a fresh session, and ask "lets do it in code" for already-solved Two Sum ->
    //     auto-opens Code Workbench with Problem Statement panel + Blank Cold-Recall Slate + Review buttons!
    await page.getByRole("button", { name: "Coach", exact: true }).click();
    await page.getByRole("button", { name: /Start new session/i }).click();
    await expect(page.getByTestId("proactive-opening")).toBeVisible();
    const composer = page.getByLabel("Message DSA Coach");
    await composer.fill("lets do it in code");
    await composer.press("Enter");

    await expect(page.getByTestId("python-code-editor")).toBeVisible();
    const statementPanel = page.getByTestId("problem-statement-panel");
    await expect(statementPanel).toBeVisible();
    await expect(statementPanel).toContainText(/nums = \[2, 7, 11, 15\]/i);

    // Because Two Sum was already solved and has saved code, it enters Reviewing mode on Blank Slate!
    await expect(page.getByTestId("cold-slate-badge")).toBeVisible();
    await expect(page.getByTestId("python-code-editor")).toContainText("raise NotImplementedError");
    await expect(page.getByRole("button", { name: "Pass", exact: true })).toBeVisible();

    // Clicking "View Saved" reveals the preserved file on disk without overwriting it!
    await page.getByRole("button", { name: /View Saved/i }).click();
    await expect(page.getByTestId("python-code-editor")).toContainText(
      "# kept across blind toggle"
    );
  });

  test("Mock interview flow (mock-only timer + Finish Mock & Debrief) and Coach-home Pattern Drill", async ({
    page,
  }) => {
    await page.goto("/");

    // On normal fresh Coach screen, NO stress timer pill is shown
    await expect(page.getByTestId("proactive-opening")).toBeVisible();
    await expect(page.getByTestId("mock-timer-pill")).not.toBeVisible();

    // Coach home Pattern Drill pill opens the real instant flashcard widget right inline
    await page.getByRole("button", { name: /3-min Pattern Drill/i }).click();
    await expect(page.getByTestId("pattern-drill-card")).toBeVisible();
    await page.getByRole("button", { name: "Close", exact: true }).click();

    // Launch Mock interview -> mock-only 45m clock + Finish Mock & Debrief button appear
    await page.getByRole("button", { name: /Mock interview/i }).click();
    await expect(page.getByTestId("mock-timer-pill")).toContainText("/ 45m");
    await expect(page.getByRole("button", { name: /Finish Mock & Debrief/i })).toBeVisible();

    await expect(page.getByRole("button", { name: "Review Code" })).toHaveCount(0);
    const draft = page.getByTestId("python-code-editor").locator(".cm-content");
    await draft.click();
    await page.keyboard.press("Home");
    await page.keyboard.type("# local draft");
    await page.reload();
    await expect(draft).toContainText("# local draft");
    await page.getByRole("button", { name: /Finish Mock & Debrief/i }).click();
    await expect(page.getByText("Insufficient evidence", { exact: true })).toBeVisible();
    await expect(page.getByTestId("mock-timer-pill")).toHaveCount(0);
    // Clicking "+ New" returns cleanly to a fresh Coach screen with no mock clock
    await page.getByRole("button", { name: /Start new session/i }).click();
    await expect(page.getByTestId("proactive-opening")).toBeVisible();
    await expect(page.getByTestId("mock-timer-pill")).not.toBeVisible();
  });
});
