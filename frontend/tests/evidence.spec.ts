import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

const dir = "../reports/phase_5/";
const answers = JSON.parse(
  readFileSync("../reports/q1_q12_answers.json", "utf8"),
);

test("Evidence tabs, all 12 official SQL queries and clipboard", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await expect(page.locator(".lead")).toBeVisible();
  await page.getByRole("link", { name: "Evidence Centre" }).click();
  const audit = page.getByRole("tab", { name: "Data Quality" });
  await expect(audit).toHaveAttribute("aria-selected", "true");
  await expect(
    page.getByRole("table", { name: "Row reconciliation" }),
  ).toContainText("316,981");
  await expect(page.locator(".quality")).toContainText("2,569");
  await page.screenshot({ path: dir + "quality.png", fullPage: true });
  await audit.press("ArrowRight");
  const questions = page.locator(".questions details");
  await expect(questions).toHaveCount(12);
  for (const [i, a] of answers.entries()) {
    const q = questions.nth(i);
    await expect(q).toContainText(a.answer_summary);
    await q.locator("summary").click();
    await expect(q.locator("table")).toBeVisible();
    expect(await q.locator("code").textContent()).toBe(a.sql_text);
    await expect(q.locator(".keyword").first()).toBeVisible();
    if (i === 0)
      await page.screenshot({ path: dir + "questions.png", fullPage: true });
    if (i === 5 || i === 10) {
      await q.getByRole("button", { name: "Copy SQL" }).click();
      await expect(q.getByText("Copied", { exact: true })).toBeVisible();
      expect(
        (await page.evaluate(() => navigator.clipboard.readText())).replaceAll(
          "\r\n",
          "\n",
        ),
      ).toBe(a.sql_text);
    }
    await q.locator("summary").click();
  }
  await page.getByText("Hourly variable contribution · 24 IST bands").click();
  await expect(
    page.getByRole("table", { name: "Hourly variable CM" }).locator("tbody tr"),
  ).toHaveCount(24);
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await expect(page.locator(".lead")).toBeVisible();
});

test("Evidence downloads match local submission files", async ({ page }) => {
  await page.goto("/#evidence");
  const links = page.locator(".downloads a");
  await expect(links).toHaveCount(5);
  for (const link of await links.all()) {
    const [item] = await Promise.all([
      page.waitForEvent("download"),
      link.click(),
    ]);
    expect(
      readFileSync(await item.path()).equals(
        readFileSync("../submission/" + item.suggestedFilename()),
      ),
    ).toBeTruthy();
  }
});

test("Phone and tablet evidence layout", async ({ page }) => {
  await page.goto("/#evidence");
  for (const width of [768, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    for (const name of ["Data Quality", "Business Questions"]) {
      await page.getByRole("tab", { name }).click();
      if (name === "Business Questions")
        await page.locator(".questions summary").nth(5).click();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      if (width === 390)
        await page.screenshot({ path: dir + name + "-mobile.png" });
    }
  }
});

test("Streamlit evidence includes SQL, quality and downloads", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:8501/evidence_centre");
  await expect(
    page.locator("h1").filter({ hasText: "Evidence Centre" }),
  ).toBeVisible({ timeout: 30000 });
  await expect(page.locator('[data-testid="stDownloadButton"]')).toHaveCount(5);
  await expect(
    page.getByRole("table", { name: "Row reconciliation" }),
  ).toContainText("316,981");
  await page.getByRole("tab", { name: "Business Questions" }).click();
  await page.getByText(/^Q12 ·/).click();
  await expect(
    page.getByText("sql/q12_experiment_night_orders_per_user.sql"),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() =>
    document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0),
  );
  await page.screenshot({ path: dir + "streamlit-mobile.png" });
});
