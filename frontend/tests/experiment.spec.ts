import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

const dir = "../reports/phase_4/";
const report = JSON.parse(
  readFileSync("../reports/experiment_report.json", "utf8"),
);
const primary = report.primary_metric;
const weeks = report.weekly_trends_and_novelty.weekly_metrics;

test("Experiment Lab agrees with the report and preserves Overview scope", async ({
  page,
}) => {
  await page.goto("/");
  const city = page.getByRole("combobox", { name: "City", exact: true });
  await city.click();
  await page.getByRole("option", { name: "Mumbai", exact: true }).click();
  await expect(page.locator(".stores tbody tr").first()).toContainText(
    "Mumbai",
  );
  await page.getByRole("link", { name: "Experiment Lab" }).click();
  await expect(page.locator(".lab canvas")).toBeVisible();
  const summary = page.getByRole("table", { name: "Assigned groups" });
  for (const arm of ["free_delivery", "control"]) {
    await expect(summary).toContainText(
      primary[arm + "_n"].toLocaleString("en-IN"),
    );
    await expect(summary).toContainText(
      report.order_level_diagnostics[arm].delivered_night_orders.toLocaleString(
        "en-IN",
      ),
    );
    await expect(summary).toContainText(primary[arm + "_mean"].toFixed(6));
    await expect(summary).toContainText(
      (report.secondary_metrics[0][arm + "_rate"] * 100).toLocaleString(
        "en-IN",
        { minimumFractionDigits: 2, maximumFractionDigits: 2 },
      ) + "%",
    );
  }
  for (const v of [
    primary.abs_diff,
    primary.bootstrap_diff_ci_low,
    primary.bootstrap_diff_ci_high,
  ])
    await expect(page.locator(".primary-effect")).toContainText(v.toFixed(6));
  await expect(page.locator(".primary-effect")).toContainText(
    primary.rel_lift_pct.toFixed(2) + "%",
  );
  await expect(page.locator(".effects tbody tr")).toHaveCount(8);
  await expect(page.locator(".effects")).toContainText("−₹12.48");
  await expect(page.locator(".effects")).toContainText("0.0814");
  await expect(page.locator(".audit")).toContainText("0.0306");
  await page.screenshot({ path: dir + "desktop.png", fullPage: true });
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/experiment")) calls.push(r.url());
  });
  const plot = page.locator(".lab .chart");
  const tip = page.getByRole("tooltip");
  await plot.hover({ position: { x: 56, y: 50 } });
  await expect(tip).toContainText("Week 1");
  const start = await tip.boundingBox();
  await plot.hover({ position: { x: 74, y: 92 } });
  await expect(tip).toContainText(weeks[0].boot_diff_ci_high.toFixed(6));
  expect((await tip.boundingBox())!.x).toBeGreaterThan(start!.x);
  await plot.hover({
    position: { x: (await plot.boundingBox())!.width - 20, y: 112 },
  });
  await expect(tip).toContainText("Week 8");
  await expect(tip).toContainText(weeks[7].abs_diff_orders_per_user.toFixed(6));
  await page.screenshot({ path: dir + "tooltip.png" });
  await page.getByText("View experiment data").click();
  const rows = page
    .getByRole("table", { name: "Weekly treatment estimates" })
    .locator("tbody tr");
  await expect(rows).toHaveCount(8);
  for (const [i, w] of weeks.entries())
    for (const k of [
      "abs_diff_orders_per_user",
      "boot_diff_ci_low",
      "boot_diff_ci_high",
    ])
      await expect(rows.nth(i)).toContainText(w[k].toFixed(6));
  expect(calls).toHaveLength(0);
  await page.goBack();
  await expect(city).toHaveText("Mumbai");
  await page.getByText("Explore break-even").click();
  await expect(page.locator(".outcome")).toBeVisible();
  await page.getByRole("link", { name: "Experiment Lab" }).click();
  await expect(summary).toBeVisible();
});
test("Direct experiment link, mobile layout and touch", async ({ browser }) => {
  const page = await browser.newPage({ hasTouch: true });
  await page.goto("/#experiment");
  await expect(page.locator(".lab canvas")).toBeVisible();
  for (const width of [1280, 960, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await page.waitForTimeout(180);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    if (width === 390 || width === 768)
      await page.screenshot({ path: dir + width + ".png", fullPage: true });
  }
  await page.locator(".lab .chart").tap({ position: { x: 55, y: 80 } });
  await expect(page.getByRole("tooltip")).toContainText("Week 1");
  await page.close();
});
test("Unavailable report can be retried", async ({ page }) => {
  let release!: () => void;
  const ready = new Promise<void>((resolve) => (release = resolve));
  await page.route(
    "**/api/experiment",
    async (route) => {
      await ready;
      await route.fulfill({
        status: 503,
        json: { detail: "Experiment report unavailable." },
      });
    },
    { times: 1 },
  );
  await page.goto("/#experiment");
  await expect(page.getByRole("status")).toContainText("Loading experiment");
  release();
  await expect(page.getByRole("alert")).toContainText(
    "Experiment report unavailable",
  );
  await page.getByText("Retry").click();
  await expect(page.locator(".lab canvas")).toBeVisible();
});
test("Streamlit fallback includes experiment evidence", async ({ page }) => {
  await page.goto("http://127.0.0.1:8501/experiment_lab");
  await expect(
    page.getByRole("heading", { name: "Experiment Lab" }),
  ).toBeVisible({ timeout: 30000 });
  await expect(
    page.locator(".st-key-experiment_weeks .scatterlayer"),
  ).toBeVisible();
  await expect(
    page.getByRole("table", { name: "Treatment effects" }),
  ).toContainText(primary.abs_diff.toFixed(6));
  await page.screenshot({ path: dir + "streamlit.png" });
});
