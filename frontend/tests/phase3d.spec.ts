import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
const dir = "../reports/phase_3d/";
async function start(page: Page) {
  await page.goto("/");
  await expect(page.locator(".profitability canvas")).toBeVisible();
}
async function aligned(page: Page, group: string, width: number) {
  await page.setViewportSize({ width, height: 960 });
  await page.evaluate(
    () =>
      new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      ),
  );
  const grid = page.locator(group);
  const boxes = await grid.locator(":scope > section").evaluateAll((nodes) =>
    nodes.map((n) => {
      const { top, bottom } = n.getBoundingClientRect();
      return {
        top,
        bottom,
        title: n.querySelector("h2")!.getBoundingClientRect().top,
      };
    }),
  );
  if (width >= 931) expect(boxes[1]).toEqual(boxes[0]);
  else expect(boxes[1].top).toBeGreaterThan(boxes[0].bottom);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    width,
  );
}
test("performance tiles and aligned city receipt before and after filtering", async ({
  page,
}) => {
  await start(page);
  await expect(page.locator(".headline svg")).toHaveCount(7);
  for (const w of [1920, 1280, 768, 390, 1440]) {
    await aligned(page, ".profitability", w);
    if (w === 1440 || w === 390) {
      await page
        .locator(".performance")
        .screenshot({ path: dir + "performance-" + w + ".png" });
      await page
        .locator(".profitability")
        .screenshot({ path: dir + "profitability-" + w + ".png" });
    }
  }
  await page.getByText("View city data").click();
  await aligned(page, ".profitability", 1440);
  await page.getByText("Hide city data").click();
  await page.getByRole("combobox", { name: "City", exact: true }).click();
  await page.getByRole("option", { name: "Bengaluru" }).click();
  await expect(page.locator(".chips")).toHaveCount(0);
  await aligned(page, ".profitability", 1280);
  await page.getByRole("combobox", { name: "Experiment group" }).click();
  await page.getByRole("option", { name: "Control" }).click();
  await expect(page.locator(".lead")).toContainText("variable");
  await aligned(page, ".profitability", 1280);
});
test("complete precise curve download, key points, pagination and receipt alignment", async ({
  page,
}) => {
  await start(page);
  const response = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" && r.url().endsWith("/api/simulator"),
  );
  await page.getByText("Explore break-even").click();
  const r = await (await response).json();
  await expect(page.locator(".economics")).toBeVisible();
  await aligned(page, ".economics", 1440);
  await page
    .locator(".economics")
    .screenshot({ path: dir + "thresholds-negative.png" });
  await page.getByText("View curve data").click();
  const panel = page.locator("#curve-details");
  await expect(panel.locator("tbody tr")).toHaveCount(9);
  await expect(panel.locator("dd").last().locator("span")).toHaveAttribute(
    "title",
    String(r.target),
  );
  for (const width of [1920, 1280, 768, 390, 1440]) {
    await aligned(page, ".economics", width);
    if (width === 390)
      await page
        .locator(".economics")
        .screenshot({ path: dir + "thresholds-390.png" });
    if (width === 390 || width === 1440)
      await panel.screenshot({ path: dir + "curve-" + width + ".png" });
  }
  const calls: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/api/simulator")) calls.push(req.url());
  });
  const download = page.waitForEvent("download");
  await page.getByText("Download full CSV").click();
  const csv = await readFile(await (await download).path(), "utf8");
  const rows = csv
    .trim()
    .split(/\r?\n/)
    .slice(1)
    .map((row) => row.split(","));
  expect(rows.map(([x, y]) => [Number(x), Number(y)])).toEqual(r.curve);
  expect(
    rows.filter((row) => row[2] === "Break-even").map((row) => Number(row[0])),
  ).toEqual([r.target]);
  const next = page.getByRole("button", { name: "Next page" });
  for (let i = 1; i < Math.ceil(rows.length / 9); i++) await next.click();
  await expect(next).toBeDisabled();
  await expect(panel.locator("tbody tr")).toHaveCount(rows.length % 9 || 9);
  await page.getByRole("button", { name: "Previous page" }).click();
  expect(calls).toHaveLength(0);
  const input = page.getByLabel("Orders per store-night", { exact: true });
  await input.fill(String(r.target + 0.0001));
  await expect(panel.locator("dd").nth(1).locator("strong")).toHaveClass(
    "gain",
  );
  await expect(page.locator(".outcome p")).toContainText("above break-even");
  await input.fill("60");
  await expect(page.locator(".economics .sum strong")).toHaveClass("gain");
  await aligned(page, ".economics", 1440);
  await page
    .locator(".economics")
    .screenshot({ path: dir + "thresholds-positive.png" });
  await expect(page.locator(".economics .lines>div")).toHaveCount(7);
  await page.getByLabel("Apply observed refunds", { exact: false }).check();
  await expect(page.locator(".economics")).toContainText("after refunds");
  await aligned(page, ".economics", 1280);
  await input.fill("0");
  await expect(page.locator(".economics .sum")).toContainText("−₹2,300.00");
  await expect(page.locator(".economics")).not.toContainText(
    "Merchandise margin",
  );
  await aligned(page, ".economics", 1280);
});
