import { test, expect, type Page } from "@playwright/test";
const dir = "../reports/phase_3d/";
async function overview(page: Page) {
  await page.goto("/");
  await expect(page.locator(".lead")).toBeVisible();
  await expect(page.locator(".brand small")).toHaveText("By Zipto");
}
async function simulator(page: Page) {
  await page.getByText("Explore break-even").click();
  await expect(page.locator(".outcome")).toBeVisible();
}
test("all menus open purple listboxes with keyboard focus, checks and viewport bounds", async ({
  page,
}) => {
  await overview(page);
  await page.getByText("View city data").click();
  async function inspect(label: string) {
    const trigger = page.getByRole("combobox", { name: label, exact: true });
    await trigger.focus();
    await trigger.press("Enter");
    const menu = page.getByRole("listbox", { name: label, exact: true });
    await expect(menu).toBeVisible();
    await expect(menu).toHaveCSS("background-color", "rgb(240, 235, 248)");
    await expect(menu).toHaveCSS("border-radius", "10px");
    await expect(menu.locator("[data-state=checked] svg")).toHaveCount(1);
    await page.keyboard.press("ArrowDown");
    await expect(menu.locator("[data-highlighted]")).toHaveCSS(
      "background-color",
      "rgb(101, 67, 157)",
    );
    await page.waitForTimeout(180);
    const box = (await menu.boundingBox())!;
    const size = page.viewportSize()!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(size.height);
    expect(box.x + box.width).toBeLessThanOrEqual(size.width);
    if (label === "City") await page.screenshot({ path: dir + "menu.png" });
    await page.keyboard.press("Escape");
    await expect(page.locator(".menu")).toHaveCount(0);
    await expect(trigger).toBeFocused();
  }
  for (const label of [
    "City",
    "Store",
    "Week (IST)",
    "Hour band (IST)",
    "Experiment group",
    "Sort cities",
    "Sort stores",
    "Weekly metric",
  ])
    await inspect(label);
  await page.setViewportSize({ width: 390, height: 700 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await inspect("Store");
  await simulator(page);
  await inspect("Baseline city");
});
test("full-width details keep siblings, scroll and canvases stable", async ({
  page,
}) => {
  await overview(page);
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/")) calls.push(r.url());
  });
  await expect(page.locator(".stores .chips")).toBeVisible();
  await expect(page.locator(".comparison h2")).toHaveText("Day VS Night");
  const charts = page.locator(".trends .chart");
  const hourly = await charts.first().boundingBox(),
    weekly = await charts.last().boundingBox();
  expect(hourly!.x).toBeLessThan(weekly!.x);
  expect(hourly!.y).toBeCloseTo(weekly!.y, 0);
  await expect(page.locator(".trends h2").first()).toHaveText("Hourly demand");
  async function check(kind: string, sibling: string) {
    const button = page.getByText("View " + kind + " data", { exact: true });
    await button.evaluate((n) => n.scrollIntoView({ block: "center" }));
    const before = await page.evaluate(() => scrollY);
    const height = await page.locator(sibling).evaluate((n) => n.clientHeight);
    const canvases = await page.locator("canvas").elementHandles();
    await button.click();
    const detail = page.locator("#" + kind + "-details");
    await expect(detail.locator("table")).toBeVisible();
    expect((await detail.boundingBox())!.width).toBe(
      (await page.locator("main:visible").boundingBox())!.width,
    );
    expect(await page.locator(sibling).evaluate((n) => n.clientHeight)).toBe(
      height,
    );
    expect(await page.evaluate(() => scrollY)).toBe(before);
    for (const canvas of canvases)
      expect(await canvas.evaluate((c) => c.isConnected)).toBe(true);
  }
  await check("city", ".receipt");
  await page.screenshot({ path: dir + "cities-expanded.png" });
  await check("hourly", ".trends section:last-child");
  await page.screenshot({ path: dir + "hourly-expanded.png" });
  await check("weekly", ".trends section:first-child");
  expect(calls).toHaveLength(0);
  await simulator(page);
  calls.length = 0;
  await check("curve", ".scenario section:first-child");
  await page.screenshot({ path: dir + "curve-expanded.png" });
  expect(calls).toHaveLength(0);
});
test("slider snaps only on manual action and restores exact engine baseline", async ({
  page,
}) => {
  await overview(page);
  const baseline = (await (await page.request.get("/api/simulator")).json())
    .inputs;
  await simulator(page);
  const volume = page.getByRole("slider");
  const field = page.getByLabel("Orders per store-night", { exact: true });
  const current = () =>
    volume.evaluate((v: HTMLInputElement) => v.valueAsNumber);
  expect(await current()).toBeCloseTo(baseline.orders_per_store_night, 11);
  await field.fill("98.375");
  expect(await current()).toBeCloseTo(98.375, 6);
  await volume.press("ArrowLeft");
  await expect(field).toHaveValue("98");
  await volume.hover();
  await expect(page.locator(".thumb-label")).toHaveCSS("opacity", "1");
  const b = (await volume.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.6, b.y + 18);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.435, b.y + 18, { steps: 6 });
  const dragged = await current();
  expect(Number.isInteger(dragged)).toBe(true);
  await expect(field).toHaveValue(String(dragged));
  await expect(page.locator(".thumb-label")).toHaveText(String(dragged));
  await page.mouse.move(b.x + b.width - 1, b.y + 18, { steps: 10 });
  await page.mouse.up();
  expect(await current()).toBe(100);
  expect((await page.locator(".track span").boundingBox())!.width).toBe(
    (await page.locator(".track").boundingBox())!.width,
  );
  await expect(page.locator(".outcome p")).toContainText("100.00 orders");
  await page.screenshot({ path: dir + "slider.png" });
  await page.getByText("Restore baseline").click();
  expect(await current()).toBeCloseTo(baseline.orders_per_store_night, 11);
  const post = page.waitForRequest((r) => r.method() === "POST");
  await page.getByLabel("Apply observed refunds", { exact: false }).check();
  expect((await post).postDataJSON()).toEqual({ ...baseline, refunds: true });
});
test("original logo and decoded favicon sizes are present across navigation", async ({
  page,
}) => {
  await overview(page);
  await expect(page).toHaveTitle(/Night Owl.*Zipto/);
  for (const size of [16, 32]) {
    const icon = page.locator(
      'link[rel=icon][sizes="' + size + "x" + size + '"]',
    );
    const src = await icon.getAttribute("href");
    expect(
      await page.evaluate(async (src) => {
        const img = new Image();
        img.src = src!;
        await img.decode();
        return [img.naturalWidth, img.naturalHeight];
      }, src),
    ).toEqual([size, size]);
  }
  const brand = await page.locator(".brand img").getAttribute("src");
  await expect(page.locator(".receipt img")).toHaveAttribute("src", brand!);
  await simulator(page);
  await expect(page.locator("main:visible .receipt img")).toHaveAttribute(
    "src",
    brand!,
  );
});
