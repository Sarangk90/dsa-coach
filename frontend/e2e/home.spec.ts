import { expect, test, type Page } from "@playwright/test";

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const FIRST_IDEA = "Read the problem. What is your first idea?";

test("Start practice says when it did not work, and can be used again", async ({ page }) => {
  await page.goto("/");
  await expect(button(page, "Start practice")).toBeVisible();
  let broken = true;
  await page.route("**/api/sessions", (route) =>
    broken && route.request().method() === "POST"
      ? route.fulfill({ status: 500, json: { detail: "The server had a problem" } })
      : route.fallback()
  );
  await button(page, "Start practice").click();
  await expect(page.getByText("The server had a problem")).toBeVisible();
  await expect(page.getByText("Preparing your session")).toHaveCount(0);
  broken = false;
  await button(page, "Start practice").click();
  await expect(page.getByTestId("python-code-editor")).toBeVisible();
});

test("Start practice opens the problem and sends no message", async ({ page }) => {
  const chats: string[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith("/chat")) chats.push(r.postDataJSON().message);
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Two Sum" })).toBeVisible();
  await button(page, "Start practice").click();
  const editor = page.getByTestId("python-code-editor");
  await expect(editor).toContainText("def two_sum");
  await expect(page.getByText(FIRST_IDEA)).toBeVisible();

  await page.reload();
  await expect(editor).toContainText("def two_sum");
  await expect(page.getByText(FIRST_IDEA)).toBeVisible();
  await expect(page.getByText("Preparing your session")).toHaveCount(0);
  expect(chats).toEqual([]);

  const composer = page.getByLabel("Message DSA Coach");
  await composer.fill("I would store the numbers that I saw");
  await composer.press("Enter");
  await expect(page.getByText(/what invariant/i)).toBeVisible();
  await expect(page.getByText(FIRST_IDEA)).toHaveCount(0);
  expect(chats).toEqual(["I would store the numbers that I saw"]);
});

test("practice without a message is offered again", async ({ page }) => {
  await page.goto("/?view=progress&tab=patterns");
  await button(page, "Practice Rotate Image").click();
  const dialog = page.getByRole("dialog").or(page.getByRole("alertdialog"));
  await expect(dialog).not.toContainText("invokes the AI Coach");
  await button(page, "Start Session").click();
  const editor = page.getByTestId("python-code-editor");
  await expect(editor).toContainText("def rotate");
  await editor.locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.insertText("def rotate(matrix):\n    matrix.reverse()");
  await button(page, "Run").click();
  await expect(page.getByText(/\d+\/\d+ passed/)).toBeVisible();

  await page.goto("/");
  await expect(page.getByTestId("proactive-opening")).toContainText("partway through Rotate Image");
  await button(page, "Open sessions history").click();
  await expect(page.getByText("Rotate Image").last()).toBeVisible();
});
