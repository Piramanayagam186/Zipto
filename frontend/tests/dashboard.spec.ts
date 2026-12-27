import { test, expect, type Page } from "@playwright/test";
const dir = "../reports/phase_3d/";
async function load(page: Page) {
  page.on("pageerror", (e) => console.error(e.message));
  await page.goto("/");
  await expect(page.locator(".lead")).toContainText("−₹21.52");
  await expect(page.locator("canvas")).toHaveCount(3);
}
test("responsive overview and simulator", async ({ page }) => {
  await load(page);
  for (const width of [1920, 1440, 1280, 768, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 });
    await page.waitForTimeout(200);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await expect(page.locator(".brand")).toBeInViewport();
    expect(
      await page
        .locator(".headline b,.headline strong")
        .evaluateAll((nodes) =>
          nodes.every((x) => x.scrollWidth <= x.clientWidth),
        ),
    ).toBe(true);

    await page.screenshot({
      path: dir + "overview-" + width + ".png",
      fullPage: true,
    });
  }
  await page.getByText("View weekly data").click();
  await expect(page.getByRole("table", { name: "Weekly data" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.getByText("Explore break-even").click();
  await expect(page.locator(".outcome")).toBeVisible();
  for (const width of [390, 768, 1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 });
    await page.waitForTimeout(150);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);

    await page.screenshot({
      path: dir + "simulator-" + width + ".png",
      fullPage: true,
    });
  }
});
test("inspect independently, switch units and apply filters", async ({
  page,
}) => {
  await load(page);
  const requests: string[] = [];
  page.on("request", (r) => requests.push(r.url()));
  const receipt = await page.locator(".receipt").innerText(),
    chart = await page
      .locator(".cities canvas")
      .evaluate((c) => (c as HTMLCanvasElement).toDataURL());
  for (const city of ["Hyderabad", "Gurugram", "Mumbai", "Bengaluru"]) {
    await page.locator(".chips").getByText(city).click();
    await expect(page.locator(".stores tbody tr")).toHaveCount(4);
    await expect(page.locator(".stores tbody tr").first()).toContainText(city);
    await expect(
      page.getByRole("combobox", { name: "City", exact: true }),
    ).toHaveText("All cities");
    expect(await page.locator(".receipt").innerText()).toBe(receipt);
    expect(
      await page
        .locator(".cities canvas")
        .evaluate((c) => (c as HTMLCanvasElement).toDataURL()),
    ).toBe(chart);
  }
  await page.getByRole("button", { name: "Total", exact: true }).click();
  expect(await page.locator(".receipt").innerText()).not.toBe(receipt);
  expect(requests).toHaveLength(0);
  async function choose(label: string, option: string | number) {
    const trigger = page.getByRole("combobox", { name: label, exact: true });
    await trigger.click();
    const row =
      typeof option === "string"
        ? page.getByRole("option", { name: option, exact: true })
        : page.getByRole("option").nth(option);
    await row.click();
    await expect(page.locator(".menu")).toHaveCount(0);
  }
  await choose("City", "Mumbai");
  await expect(page.locator(".stores tbody tr").first()).toContainText(
    "Mumbai",
  );
  await choose("Store", "SMUM00");
  await expect(page.locator(".stores tbody tr")).toHaveCount(1);
  await choose("Week (IST)", 1);
  await choose("Experiment group", "Control");
  await expect(page.locator(".lead")).toContainText("variable");
  await choose("Hour band (IST)", 2);
  await expect(page.locator(".lead")).toContainText("Day contribution");
  await page.getByText("Reset filters").click();
  await expect(page.locator(".lead")).toContainText("−₹21.52");
});
test("cursor tracking and no chart requests", async ({ page }) => {
  await load(page);
  let calls = 0;
  page.on("request", () => calls++);
  for (const selector of [
    ".cities",
    ".trends section:first-child",
    ".trends section:last-child",
    ".outcome",
  ]) {
    if (selector === ".outcome") {
      await page.getByText("Explore break-even").click();
      await expect(page.locator(".outcome canvas")).toBeVisible();
    }
    const chart = page.locator(selector + " .chart");
    await chart.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await page.evaluate(() => new Promise(requestAnimationFrame));
    await page.evaluate(() => new Promise(requestAnimationFrame));
    const b = (await chart.boundingBox())!;
    const y = b.y + (selector === ".cities" ? 30 : 100);
    const start = calls;
    await page.mouse.move(b.x + 160, y);
    const tip = page.locator(".tooltip:visible");
    await expect(tip).toBeVisible();
    if (selector === ".cities") await expect(tip).toContainText("Hyderabad");
    const first = (await tip.boundingBox())!;
    await page.mouse.move(b.x + 240, y);
    const next = (await tip.boundingBox())!;
    expect(next.x - first.x).toBeCloseTo(80, 0);
    expect(next.x + next.width).toBeLessThan(1440);
    expect(calls).toBe(start);
    if (selector === ".cities")
      await page.screenshot({ path: dir + "tooltip.png" });
  }
});
test("touch tools and collision handling", async ({ browser }) => {
  const context = await browser.newContext({
    hasTouch: true,
    viewport: { width: 390, height: 844 },
  });
  const page = await context.newPage();
  await load(page);
  const city = page.locator(".cities .chart");
  await city.tap({ position: { x: 193, y: 30 } });
  const tip = page.locator(".tooltip:visible");
  await expect(tip).toContainText("Hyderabad");
  const box = (await tip.boundingBox())!;
  expect(box.x + box.width).toBeLessThan(390);
  expect(box.x).toBeGreaterThan(0);
  await page.locator(".chips button").last().tap();
  await expect(tip).toHaveCount(0);
  await context.close();
});
test("preserve scroll and reject late scenarios", async ({ page }) => {
  await load(page);
  await page.evaluate(() => window.scrollTo(0, 115));
  const before = await page.evaluate(() => scrollY);
  expect(before).toBeGreaterThan(0);
  await page.getByText("Explore break-even").click();
  await expect(page.locator(".outcome")).toBeVisible();
  await page.route("**/api/simulator", async (r) => {
    if (r.request().postDataJSON().orders_per_store_night === 40)
      await new Promise((resolve) => setTimeout(resolve, 600));
    await r.continue();
  });
  const input = page.getByLabel("Orders per store-night", { exact: true });
  const request = page.waitForRequest((r) => r.method() === "POST");
  await input.fill("40");
  await request;
  await input.fill("53");
  await expect(page.locator(".outcome p")).toContainText("53.00 orders");
  await page.waitForTimeout(650);
  await expect(page.locator(".outcome p")).toContainText("53.00 orders");
  await page.getByLabel("Volume slider").press("ArrowRight");
  await expect(input).toHaveValue("54");
  await page.getByText("Back to Overview").click();
  await expect(page.locator(".lead")).toBeVisible();
  expect(await page.evaluate(() => scrollY)).toBe(before);
});
test("simulator edits, refund toggle, zero and restore", async ({ page }) => {
  await load(page);
  await page.getByText("Explore break-even").click();
  const input = page.getByLabel("Orders per store-night", { exact: true });
  const initial = await input.inputValue();
  await input.fill("60");
  await expect(page.locator(".outcome")).toContainText("above break-even");
  await page.getByLabel("Apply observed refunds", { exact: false }).check();
  await expect(page.locator(".outcome")).toContainText("Refund-adjusted");
  await input.fill("0");
  await expect(page.locator(".outcome")).toContainText("−₹2,300.00");
  await page.getByText("Restore baseline").click();
  await expect(input).toHaveValue(initial);
  await expect(page.locator(".outcome")).toContainText("−₹21.52");
  await page.getByText("Back to Overview").click();
  await expect(page.locator(".lead")).toBeVisible();
});
