import { expect, test } from "@playwright/test";

test("Demand Insights loads the cohorts, then the selected forecast and city", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Demand Insights" }).click();
  await expect(page.locator(".demand .lead")).toContainText("+0.002 orders");
  await expect(page.locator(".demand .stats")).toContainText("8,968");
  await expect(page.locator(".demand-gaps")).toContainText("-0.053");
  const chart = page.locator(".demand .chart");
  await chart.hover({ position: { x: 110, y: 100 } });
  await expect(page.getByRole("tooltip")).toContainText("3.454");
  const x = (await page.getByRole("tooltip").boundingBox())!.x;
  await chart.hover({ position: { x: 145, y: 100 } });
  expect((await page.getByRole("tooltip").boundingBox())!.x).toBeGreaterThan(x);
  await page
    .getByRole("tab", { name: "Customer Behaviour" })
    .press("ArrowRight");
  await expect(page.locator(".demand .lead")).toContainText("13,671");
  await expect(
    page.getByRole("table", { name: "Rolling backtest" }),
  ).toContainText("4.09%");
  const width = (await chart.boundingBox())!.width;
  await chart.hover({ position: { x: width - 30, y: 110 } });
  await expect(page.getByRole("tooltip")).toContainText("3,355");
  await page.getByRole("combobox", { name: "Forecast area" }).click();
  await page.getByRole("option", { name: "Bengaluru" }).click();
  await expect(page.locator(".demand .lead")).toContainText("4,555");
  await page.getByText("Daily forecast for all 28 nights").click();
  await expect(
    page.getByRole("table", { name: "Daily forecasts" }).locator("tbody tr"),
  ).toHaveCount(28);
  await page.getByRole("link", { name: "Overview" }).click();
  await expect(page.locator(".lead")).toContainText("−₹21.52");
});

test("Demand deep link, compact navigation and touch", async ({ browser }) => {
  const page = await browser.newPage({ hasTouch: true });
  await page.goto("/#demand");
  for (const section of ["Customer Behaviour", "Demand Forecast"]) {
    await page.getByRole("tab", { name: section }).click();
    await expect(page.locator(".demand canvas")).toBeVisible();
    for (const width of [1440, 768, 540, 390, 320]) {
      await page.setViewportSize({ width, height: 860 });
      await page.waitForTimeout(160);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      await expect(
        page.getByRole("link", { name: "Demand Insights" }),
      ).toBeInViewport();
      if ([1440, 390].includes(width))
        await page.screenshot({
          path: "test-results/" + section.split(" ")[0] + width + ".png",
          fullPage: true,
        });
    }
    await page.locator(".demand .chart").tap({ position: { x: 70, y: 100 } });
    await expect(page.getByRole("tooltip")).toBeVisible();
  }
  await page.close();
});

test("Streamlit bonus findings and mobile navigation", async ({ page }) => {
  await page.goto("http://127.0.0.1:8501/demand_insights");
  await expect(
    page.getByRole("heading", { name: "Demand Insights" }),
  ).toBeVisible({ timeout: 30000 });
  await expect(
    page.getByRole("table", { name: "Daytime orders per customer" }),
  ).toContainText("3.439");
  await page.getByRole("tab", { name: "Demand Forecast" }).click();
  await expect(
    page.getByRole("table", { name: "Weekly night demand" }),
  ).toContainText("3,480");
  await expect(
    page.getByRole("table", { name: "Daily network backtests" }),
  ).toContainText("4.09%");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(
    page.locator(".st-key-projected_demand .scatterlayer .trace"),
  ).toHaveCount(2);
  await expect(
    page.locator(".st-key-projected_demand .scatterlayer"),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/streamlit-demand.png" });
  await expect(
    page.locator(".st-key-header_links").getByText("Demand Insights"),
  ).toBeInViewport();
});
