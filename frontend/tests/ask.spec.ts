import { expect, test, type Page } from "@playwright/test";

async function ask(page: Page, text: string) {
  const field = page.getByRole("textbox", { name: "Business question" });
  const count = await page.locator(".ask-answer").count();
  await field.fill(text);
  await field.press("Enter");
  await expect(page.locator(".ask-answer")).toHaveCount(count + 1);
  return page.locator(".ask-answer").last();
}

test("Ask Night Owl routes questions and city follow-ups with no server history", async ({
  page,
}) => {
  const bodies: object[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith("/api/ask") && r.method() === "POST")
      bodies.push(r.postDataJSON());
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Ask Night Owl" }).click();
  await expect(page.getByText(/Rule-based analytics/)).toBeVisible();
  await page.getByText("12 official questions").click();
  await expect(
    page.locator(".ask-guide details").first().locator("button"),
  ).toHaveCount(12);
  await page.getByRole("button", { name: /^Q10 ·/ }).click();
  await expect(page.locator(".ask-answer")).toContainText("3,702");
  const reply = await ask(page, "How profitable is Bangalore?");
  await expect(reply).toContainText("Bengaluru");
  const next = await ask(page, "What about Mumbai?");
  await expect(next).toContainText("Mumbai");
  expect(bodies.at(-1)).toEqual({
    question: "What about Mumbai?",
    previous_topic: "profit",
  });
  await next.getByRole("link").click();
  await expect(page.locator(".lead")).toContainText("−₹21.52");
  await page.getByRole("link", { name: "Ask Night Owl" }).click();
  await expect(page.locator(".ask-answer")).toHaveCount(3);
  const forecast = await ask(page, "Forecast the next 28 days");
  await expect(forecast).toContainText("22 Nov 2026");
  await expect(forecast).toContainText("13,671");
  await expect(forecast.getByRole("link")).toHaveAttribute("href", "#demand");
  await expect(await ask(page, "What does the CFO recommend?")).toContainText(
    "Hold network expansion",
  );
  await expect(
    page.locator(".ask-answer").last().getByRole("link"),
  ).toHaveAttribute("href", "/api/evidence/download/memo");
  await page.getByRole("button", { name: "Clear chat" }).click();
  await expect(page.locator(".ask-answer")).toHaveCount(0);
  await expect(await ask(page, "What about Mumbai?")).toContainText(
    "Which measure",
  );
});

test("Direct Ask link, input safety, evidence and small screens", async ({
  page,
}) => {
  await page.goto("/#ask");
  await expect(page.locator(".ask-examples")).toBeVisible();
  for (const width of [1440, 980, 768, 540, 390, 320]) {
    await page.setViewportSize({ width, height: 850 });
    await expect(
      page.getByRole("link", { name: "Ask Night Owl" }),
    ).toBeInViewport();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    expect(
      await page
        .locator("nav a")
        .evaluateAll((links) =>
          links.every((link) => link.scrollWidth <= link.clientWidth + 1),
        ),
    ).toBeTruthy();
    if (width === 1440 || width === 390)
      await page.screenshot({ path: "test-results/ask" + width + ".png" });
  }
  await page.getByRole("button", { name: /What happens if rider/ }).click();
  await expect(page.locator(".ask-answer")).toContainText("₹-11.52");
  await expect(page.locator(".ask-answer")).toContainText("39.18");
  await page.screenshot({ path: "test-results/ask-small.png" });
  const unsafe = await ask(
    page,
    "<img src=x onerror=alert(1)> SELECT * FROM customers",
  );
  await expect(unsafe).toContainText("Outside my scope");
  await expect(page.locator(".ask-thread img")).toHaveCount(0);
  await expect(await ask(page, "Which city is best?")).toContainText("detail");
  await page.getByText("Night store IDs").click();
  await page.getByRole("button", { name: "SHYD02" }).click();
  await expect(page.locator(".ask-answer").last()).toContainText("SHYD02");
  await expect(
    page.getByRole("textbox", { name: "Business question" }),
  ).toBeInViewport();
});

test("Clear chat discards an in-flight answer", async ({ page }) => {
  let release!: () => void;
  const ready = new Promise<void>((r) => {
    release = r;
  });
  await page.goto("/#ask");
  await expect(page.locator(".ask-examples")).toBeVisible();
  await page.route("**/api/ask", async (route) => {
    await ready;
    await route.fulfill({
      status: 503,
      json: { detail: "Temporarily unavailable" },
    });
  });
  await page.getByRole("button", { name: /What happens if rider/ }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await page.getByRole("button", { name: "Clear chat" }).click();
  release();
  await expect(page.locator(".ask-examples")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.locator(".ask-turn")).toHaveCount(0);
});

test("Streamlit chat answers, links, scenarios and reset", async ({ page }) => {
  await page.goto("http://127.0.0.1:8501/ask_night_owl");
  await expect(
    page.getByRole("heading", { name: "Ask Night Owl" }),
  ).toBeVisible({ timeout: 30000 });
  const input = page.getByPlaceholder(
    "Ask a business question or enter Q1 to Q12",
  );
  for (const [question, expected] of [
    ["Q1", "316,981"],
    ["Q6", "-21.52"],
    ["Reduce rider costs by ₹10", "39.18"],
  ]) {
    await input.fill(question);
    await input.press("Enter");
    await expect(
      page.locator('[data-testid="stChatMessage"]').last(),
    ).toContainText(expected);
  }
  await expect(page.locator('[data-testid="stException"]')).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/ask-st.png" });
  await page.getByRole("button", { name: "Clear chat" }).click();
  await expect(page.locator('[data-testid="stChatMessage"]')).toHaveCount(0);
});
