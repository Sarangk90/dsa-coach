import { test, expect } from "@playwright/test";

test("Ink & Iris opening fits compact laptops and narrow phones", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.route("**/api/bootstrap", async (route) => {
    const res = await route.fetch();
    await route.fulfill({ json: { ...(await res.json()), ai: { available: true } } });
  });
  await page.route("**/api/dashboard?*", async (route) => {
    const data = await (await route.fetch()).json();
    data.profile.name = "Sarang";
    data.profile.days_to_interview = -124;
    data.stats.completed = 91;
    data.stats.readiness_score = 60;
    data.stats.memory_health = { fresh: 21, fading: 27, rusty: 43 };
    await route.fulfill({ json: data });
  });
  await page.route("**/briefing**", async (route) => {
    const data = await (await route.fetch()).json();
    data.review_plan = {
      mode: "rusty_pattern",
      items: [
        "Path Sum II",
        "Construct Binary Tree from Preorder and Inorder Traversal",
        "Kth Smallest Element in a BST",
      ].map((title, i) => ({ title, quest_id: String(i) })),
    };
    data.opening_message = "Welcome back!";
    await route.fulfill({ json: data });
  });
  await page.goto("/");
  const title = page.getByRole("heading", { name: /Welcome back, Sarang/ });
  await expect(title).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await expect(title).toHaveCSS("font-size", "32px");
  await expect(title).toHaveCSS("font-family", /Newsreader/);
  await expect(page.getByRole("button", { name: /Start warm-up/ })).toBeInViewport({ ratio: 1 });
  await expect(page.getByLabel("Message DSA Coach")).toBeInViewport({ ratio: 1 });
  await expect(page.getByText(/-124/)).toHaveCount(0);
  await page.setViewportSize({ width: 1600, height: 950 });
  await expect(title).toHaveCSS("font-size", "42px");
  await page.setViewportSize({ width: 360, height: 740 });
  await expect(title).toHaveCSS("font-size", "28px");
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: /switch to dark/i }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("button", { name: /Start warm-up/ })).toHaveCSS(
    "background-color",
    "rgb(105, 94, 213)"
  );
  await page.getByRole("button", { name: "Progress" }).click();
  await expect(page.getByText("Estimated recall")).toBeVisible();
  await expect(page.getByText(/Date passed/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test("a single question uses the same blind review mode as the full warm-up", async ({ page }) => {
  await page.route("**/briefing**", async (route) => {
    const data = await (await route.fetch()).json();
    data.review_plan = {
      mode: "yesterday",
      items: [
        { title: "Two Sum", quest_id: "arrays_hashing_two_sum" },
        { title: "Group Anagrams", quest_id: "arrays_hashing_group_anagrams" },
      ],
    };
    await route.fulfill({ json: data });
  });
  await page.goto("/");
  await page.route("**/mode", async (route) => {
    const sid = route.request().url().split("/").at(-2);
    await route.fulfill({ json: { id: sid, mode: "reviewing", blind_mode: true, metadata: {} } });
  });
  const mode = page.waitForRequest(
    (req) => req.method() === "PATCH" && req.url().endsWith("/mode")
  );
  const chat = page.waitForRequest((req) => req.url().endsWith("/chat"));
  await page.getByRole("button", { name: "Just one question" }).click();
  expect((await mode).postDataJSON()).toMatchObject({
    mode: "reviewing",
    quest_id: "arrays_hashing_two_sum",
    blind_mode: true,
  });
  expect((await chat).postDataJSON().message).toContain("only Two Sum");
});

test("a logged review cannot override the learner's chosen next problem", async ({ page }) => {
  await page.route("**/api/dashboard?*", async (route) => {
    const data = await (await route.fetch()).json();
    data.review_batch.today = [
      { quest_id: "linked_list_remove_nth", title: "Remove Nth Node From End of List" },
    ];
    await route.fulfill({ json: data });
  });
  await page.route("**/chat", async (route) => {
    const events = [
      [
        "state_updated",
        {
          rep_logged: {
            kind: "review",
            title: "Two Sum",
            quest_id: "arrays_hashing_two_sum",
            message: "Saved. Next review 2030-01-05.",
          },
        },
      ],
      [
        "state_updated",
        {
          workflow_state: { mode: "reviewing", current_quest: "design_lru_cache" },
          open_workbench: true,
        },
      ],
      ["text_delta", { text: "LRU Cache is open in the workbench." }],
      ["done", {}],
    ];
    await route.fulfill({
      contentType: "text/event-stream",
      body: events
        .map(([e, d]) => "event: " + e + "\ndata: " + JSON.stringify(d) + "\n\n")
        .join(""),
    });
  });
  await page.goto("/");
  const input = page.getByLabel("Message DSA Coach");
  await input.fill("Mark Two Sum reviewed and move on to LRU Cache");
  await input.press("Enter");
  await expect(page.getByText("Saved. Next review 2030-01-05.")).toBeVisible();
  await expect(page.getByText("LRU Cache is open in the workbench.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Next.*Remove Nth/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Dismiss", exact: true }).click();
  await expect(page.getByText("Saved. Next review 2030-01-05.")).toHaveCount(0);
  await expect(input).toBeEnabled();
});

test("move Python from a conversation to the scratchpad, run and replay locally", async ({
  page,
}) => {
  await page.goto("/");
  const input = page.getByLabel("Message DSA Coach");
  await input.fill("Show a scratch example");
  await input.press("Enter");
  await page.getByRole("button", { name: "Open in editor" }).click();
  const editor = page.getByTestId("python-code-editor");
  await expect(editor).toContainText("print(total)");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByText("15", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Run & visualize" }).click();
  await expect(page.getByText("Execution replay")).toBeVisible();
  const slider = page.getByRole("slider", { name: "Trace step" });
  await expect(page.getByRole("button", { name: "Replay", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true"
  );
  await page.getByRole("button", { name: /Ask Coach about step/ }).click();
  await expect(input).toHaveValue(/Execution replay/);
  await expect(input).not.toHaveValue(/total|nums|[{}]/);
  await expect(input).toBeFocused();
  await input.fill("");
  await page.getByText("Predict Next", { exact: true }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Predict the effect of this line")).toBeVisible();
  await expect(slider).toBeDisabled();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("Predict Step 2")).toBeVisible();
  await page.getByText("Predict Next", { exact: true }).click();
  await slider.press("End");
  await expect(page.getByText("total=", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Back to code/ }).click();
  await expect(editor).toContainText("print(total)");
  await page.getByRole("button", { name: "Close workbench drawer" }).click();
  await page.getByRole("button", { name: "Visualize this" }).click();
  await expect(page.getByTestId("inline-dsviz")).toBeVisible();
  await page.getByRole("button", { name: "Expand in Workbench" }).click();
  await expect(page.getByRole("button", { name: "Visualization", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true"
  );
});

test("Visual lab supports prediction, transfer and runnable examples without chat", async ({
  page,
}) => {
  let chats = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/chat")) chats++;
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Visual lab" }).click();
  const lab = page.getByRole("region", { name: "Visual lab" });
  await lab.getByRole("button", { name: "LRU cache" }).click();
  await lab.getByText("Predict Next").click();
  await lab.getByRole("button", { name: "Next", exact: true }).click();
  await lab.getByText("Reveal Step").click();
  await expect(lab.getByText("Request B · Miss")).toBeVisible();
  await lab.getByRole("button", { name: "Change example" }).click();
  await expect(lab.getByText(/Capacity 3/)).toBeVisible();
  await lab.getByRole("button", { name: "Breadth-first search" }).click();
  await expect(lab.getByText("Visit A · Distance 0")).toBeVisible();
  await lab.getByRole("button", { name: "Grid paths" }).click();
  await lab.getByRole("button", { name: "Open in editor" }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByText(/\[1, 3, 6\]/)).toBeVisible();
  expect(chats).toBe(0);
});

test("motion follows the learner's preference without changing trace navigation", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  const lab = page.getByRole("button", { name: "Visual lab" });
  await lab.hover();
  await page.mouse.down();
  await expect(lab).toHaveCSS("scale", "0.978");
  await page.mouse.up();
  const region = page.getByRole("region", { name: "Visual lab" });
  await expect(region).toHaveCSS("animation-name", "studio-rise");
  const next = region.getByRole("button", { name: "Next", exact: true });
  const moved = () =>
    next.evaluate((button) => {
      if (!(button instanceof HTMLButtonElement)) throw new Error("Expected a step button");
      button.click();
      return new Promise<boolean>((resolve) =>
        requestAnimationFrame(() =>
          resolve(
            [...document.querySelectorAll("[data-trace-item]")].some((el) =>
              el
                .getAnimations()
                .some(
                  (a) =>
                    a.effect instanceof KeyframeEffect &&
                    a.effect.getKeyframes().some((frame) => frame.transform)
                )
            )
          )
        )
      );
    });
  expect(await moved()).toBe(true);
  await expect(region.getByText("Step 2 / 4")).toBeVisible();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(region).toHaveCSS("animation-name", "none");
  expect(await moved()).toBe(false);
  await expect(region.getByText("Step 3 / 4")).toBeVisible();
  await region.getByRole("button", { name: "Open in editor" }).click();
  await expect(page.getByLabel("Workbench drawer", { exact: true })).toHaveCSS(
    "animation-name",
    "none"
  );
});

test("revealed review opens a real workbench trace and restores it after reload", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByTestId("proactive-opening")).toBeVisible();
  const id = await page.evaluate(async () => {
    const { csrf_token } = await (await fetch("/api/bootstrap")).json();
    const r = await fetch("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
      body: JSON.stringify({
        mode: "reviewing",
        quest_id: "arrays_hashing_two_sum",
        blind_mode: false,
      }),
    });
    return (await r.json()).id;
  });
  await page.goto("/?view=coach&session=" + id);
  const composer = page.getByLabel("Message DSA Coach");
  await composer.fill("Visualize this approach");
  await composer.press("Enter");
  const pane = page.getByLabel("Workbench drawer", { exact: true });
  await expect(pane.getByText("Sliding Window Trace")).toBeVisible();
  await pane.getByRole("button", { name: "Code", exact: true }).click();
  await page.getByRole("button", { name: /Open visualization · Sliding Window Trace/ }).click();
  await expect(pane.getByRole("button", { name: "Visualization", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true"
  );
  await page.reload();
  await expect(pane.getByText("Sliding Window Trace")).toBeVisible();
  await page.getByRole("button", { name: "Workbench", exact: true }).click();
  await expect(pane).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("button", { name: /Open visualization/ })).toBeVisible();
  await expect(pane).toHaveCount(0);
  await page.getByRole("button", { name: /Open visualization · Sliding Window Trace/ }).click();
  await expect(pane.getByText("Sliding Window Trace")).toBeVisible();
});

test("two traces remain selectable and ordinary updates respect a closed Workbench", async ({
  page,
}) => {
  const graph = {
    kind: "graph",
    title: "Weighted route",
    steps: [
      {
        label: "Visit A",
        nodes: [
          { id: "A", label: "A" },
          { id: "B", label: "B", status: "target" },
        ],
        edges: [{ from: "A", to: "B", weight: 17 }],
      },
    ],
  };
  let first = true;
  await page.route("**/chat", async (route) => {
    const events: [string, unknown][] = first
      ? [
          ["visual_trace", graph],
          ["visual_trace", { ...graph, title: "Second route" }],
        ]
      : [
          [
            "state_updated",
            { workflow_state: { mode: "practicing", current_quest: "arrays_hashing_two_sum" } },
          ],
        ];
    first = false;
    events.push(["text_delta", { text: "Choose a route." }], ["done", {}]);
    await route.fulfill({
      contentType: "text/event-stream",
      body: events
        .map(([e, d]) => "event: " + e + "\ndata: " + JSON.stringify(d) + "\n\n")
        .join(""),
    });
  });
  await page.goto("/");
  const composer = page.getByLabel("Message DSA Coach");
  await composer.fill("Compare routes");
  await composer.press("Enter");
  const pane = page.getByLabel("Workbench drawer", { exact: true });
  await expect(pane.getByText("Second route")).toBeVisible();
  await page.getByRole("button", { name: /Open visualization · Weighted route/ }).click();
  await expect(pane.getByText("Weighted route")).toBeVisible();
  await expect(pane.getByText("17", { exact: true })).toBeVisible();
  await expect(pane.getByLabel("Target")).toHaveCount(1);
  await page.getByRole("button", { name: "Close workbench drawer" }).click();
  await composer.fill("Continue");
  await composer.press("Enter");
  await expect(page.getByText("Choose a route.")).toHaveCount(2);
  await expect(pane).toHaveCount(0);
});

test("relearn without grading, recover hidden reviews and keep talking while paused", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/");
  const id = await page.evaluate(async () => {
    const { csrf_token } = await (await fetch("/api/bootstrap")).json();
    return (
      await (
        await fetch("/api/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
          body: JSON.stringify({
            mode: "reviewing",
            quest_id: "arrays_hashing_two_sum",
            blind_mode: true,
          }),
        })
      ).json()
    ).id;
  });
  await page.goto("/?view=coach&session=" + id);
  const details = page.getByRole("button", { name: /Review details/ });
  const composer = page.getByLabel("Message DSA Coach");
  const sheet = page.getByRole("dialog", { name: "Review details" });
  const top = page.getByRole("button", { name: /Open reviews/ });
  await expect(details).toBeVisible();
  await composer.fill("My unfinished answer");
  const y = (await composer.boundingBox())!.y;
  await details.click();
  await expect(sheet).toBeVisible();
  expect((await composer.boundingBox())!.y).toBe(y);
  await page.keyboard.press("Escape");
  await expect(details).toBeFocused();
  await page.getByRole("button", { name: "Teach me", exact: true }).click();
  await expect(details).toContainText("Relearning");
  await expect(composer).toHaveValue("My unfinished answer");
  const requests: string[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith("/drill/record")) requests.push(r.url());
  });
  const pace = page.getByRole("button", { name: /Help me start from scratch/ });
  await expect(pace).toBeVisible();
  const attempt = () =>
    page.evaluate(
      async (id) => (await (await fetch("/api/sessions/" + id)).json()).metadata.review_queue[0],
      id
    );
  const before = await attempt();
  const response = page.waitForResponse((r) => r.url().endsWith("/chat"));
  await pace.click();
  const chat = await response;
  await chat.finished();
  expect(chat.request().postDataJSON()).toMatchObject({
    message: "Help me start from scratch",
  });
  expect(await attempt()).toEqual(before);
  expect(requests).toEqual([]);
  await expect(composer).toHaveValue("My unfinished answer");
  await expect(page.getByRole("button", { name: "Try explaining" })).toBeVisible();
  await page.getByRole("button", { name: "Workbench", exact: true }).click();
  const editor = page.getByTestId("python-code-editor").locator(".cm-content");
  await editor.click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.insertText("print(12345)");
  await page.getByRole("button", { name: "Close workbench drawer" }).click();
  await page.getByRole("button", { name: "Hide reviews" }).click();
  await page.reload();
  await expect(top).toBeVisible();
  await expect(details).toHaveCount(0);
  await expect(composer).toHaveValue("My unfinished answer");
  await top.click();
  await expect(sheet).toContainText("Ungraded");
  await page.keyboard.press("Escape");
  await expect(top).toBeFocused();
  await top.click();
  await sheet.getByRole("button", { name: "Pause reviews" }).click();
  await expect(details).toContainText("Reviews paused");
  await composer.fill("Show a scratch example");
  await composer.press("Enter");
  await expect(page.getByRole("button", { name: "Open in editor" })).toBeVisible();
  await page.setViewportSize({ width: 360, height: 740 });
  await top.click();
  await expect(sheet).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await sheet.getByRole("button", { name: "Resume reviews" }).click();
  await expect(details).toContainText("Relearning");
  await details.click();
  await sheet.getByRole("button", { name: "Finish for today" }).click();
  await expect(top).toHaveAccessibleName(/complete/);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole("button", { name: "Workbench", exact: true }).click();
  await expect(editor).toContainText("12345");
  await expect(page.getByRole("button", { name: "Copy code" })).toBeVisible();
  await expect(composer).toBeEnabled();
});

test("streamed examples preserve a map of seen indices", async ({ page }) => {
  await page.route("**/chat", async (route) => {
    const text =
      "\x60\x60\x60dsviz\n" +
      JSON.stringify({
        kind: "array",
        title: "Look up complements",
        steps: [{ label: "Check", values: [3, 5, 2], state: { seen: { 3: 0, 5: 1 } } }],
      }) +
      "\n\x60\x60\x60";
    const chunks = [text.slice(0, 5), text.slice(5)].map(
      (part) => "event: text_delta\ndata: " + JSON.stringify({ text: part }) + "\n\n"
    );
    await route.fulfill({
      contentType: "text/event-stream",
      body: chunks.join("") + "event: done\ndata: {}\n\n",
    });
  });
  await page.goto("/");
  const composer = page.getByLabel("Message DSA Coach");
  await composer.fill("Show me the map");
  await composer.press("Enter");
  await expect(page.getByTestId("inline-dsviz")).toContainText('{"3":0,"5":1}');
});

test("keyboard review list stays open and passing outcomes are visible", async ({ page }) => {
  await page.goto("/");
  const id = await page.evaluate(async () => {
    const { csrf_token } = await (await fetch("/api/bootstrap")).json();
    return (
      await (
        await fetch("/api/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
          body: JSON.stringify({
            mode: "reviewing",
            quest_id: "arrays_hashing_two_sum",
            blind_mode: true,
          }),
        })
      ).json()
    ).id;
  });
  await page.route("**/sessions/" + id + "/messages*", async (route) => {
    const result = await (await route.fetch()).json();
    const m = result.session.metadata;
    m.study_date = "2025-01-05";
    m.review_queue[0].status = "independent";
    m.review_queue[0].next_review_date = "2025-01-06";
    m.review_queue.push({ key: "new", title: "Next question", status: "pending", hints: 0 });
    await route.fulfill({ json: result });
  });
  await page.goto("/?view=coach&session=" + id);
  const button = page.getByRole("button", { name: /Review details/ });
  await expect(button).toContainText("Recalled independently");
  await button.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Review details" });
  const list = dialog.locator("summary");
  await list.press("Enter");
  await expect(dialog.getByText("Next question", { exact: true })).toBeVisible();
  await list.press("Space");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("2025");
  await expect(dialog).not.toContainText("tomorrow");
  await dialog.getByRole("button", { name: "Minimize reviews" }).press("Enter");
  await expect(button).toBeFocused();
});

test("a prediction survives expansion and earlier examples stay inspectable", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
  await page.route("**/chat", async (route) => {
    const title = route.request().postDataJSON().message;
    const text =
      "\x60\x60\x60dsviz\n" +
      JSON.stringify({
        kind: "array",
        title,
        steps: [
          {
            label: "Start here",
            values: [1, 2, 3],
            pointers: { i: 0 },
            explanation: "We chose 1.",
          },
          {
            label: "Found a pair",
            values: [1, 2, 3],
            pointers: { i: 1 },
            explanation: "Save the pair.",
          },
        ],
      }) +
      "\n\x60\x60\x60";
    await route.fulfill({
      contentType: "text/event-stream",
      body:
        "event: text_delta\ndata: " + JSON.stringify({ text }) + "\n\nevent: done\ndata: {}\n\n",
    });
  });
  await page.goto("/");
  const input = page.getByLabel("Message DSA Coach");
  await input.fill("Choose cards");
  await input.press("Enter");
  const example = page.getByTestId("inline-dsviz").first();
  await example.getByText("Predict Next").click();
  await example.getByRole("button", { name: "Next", exact: true }).click();
  await expect(example.getByText("Predict Step 2")).toBeInViewport({ ratio: 1 });
  await expect(example.getByText("Start here")).toBeInViewport({ ratio: 1 });
  await example.getByText("Expand in Workbench").click();
  const drawer = page.getByLabel("Workbench drawer", { exact: true });
  await expect(drawer.getByText("Predict Step 2")).toBeVisible();
  await expect(drawer).not.toContainText("Found a pair");
  await drawer.getByText("Reveal Step").click();
  await page.getByRole("button", { name: "Close workbench drawer" }).click();
  await expect(example.getByText("Found a pair")).toBeVisible();
  await input.fill("Try other cards");
  await input.press("Enter");
  await example.getByText(/View earlier example/).click();
  await expect(example.getByText("Found a pair")).toBeVisible();
  await example.getByText(/Ask Coach about step/).click();
  await expect(input).toHaveValue(/Choose cards, step 2/);
  await expect(input).not.toHaveValue(/[{}]/);
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width
    );
    await expect(example.getByText("Found a pair")).toBeVisible();
  }
});

test("a quiz that expired in another tab cannot send an answer or overwrite the draft", async ({
  page,
}) => {
  await page.goto("/");
  const id = await page.evaluate(async () => {
    const { csrf_token } = await (await fetch("/api/bootstrap")).json();
    return (
      await (
        await fetch("/api/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
          body: JSON.stringify({
            mode: "reviewing",
            quest_id: "arrays_hashing_two_sum",
            blind_mode: true,
          }),
        })
      ).json()
    ).id;
  });
  await page.goto("/?view=coach&session=" + id);

  const composer = page.getByLabel("Message DSA Coach");
  await composer.fill("Quiz me");
  await composer.press("Enter");
  const choice = page
    .getByTestId("inline-qna-card")
    .getByRole("button", { name: /Sliding Window/ });
  await expect(choice).toBeEnabled();
  await composer.fill("My draft");
  await page.evaluate(async (id) => {
    const { csrf_token } = await (await fetch("/api/bootstrap")).json();
    const response = await fetch("/api/sessions/" + id + "/warmup", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Coach-Token": csrf_token },
      body: JSON.stringify({ action: "skip" }),
    });
    if (!response.ok) throw Error("Could not skip");
  }, id);
  const submitted: string[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith("/chat")) submitted.push(r.url());
  });
  await choice.click();
  await expect(page.getByText(/This check has expired/)).toBeVisible();
  await expect(page.getByTestId("inline-qna-card").getByText("Expired")).toBeVisible();
  await expect(page.getByTestId("inline-qna-card").getByText("Answered")).toHaveCount(0);
  await expect(composer).toHaveValue("My draft");
  await expect(page.getByText(/Retry score/)).toHaveCount(0);
  expect(submitted).toHaveLength(0);
});
