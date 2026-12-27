import { expect, test } from "@playwright/test";

test("Streamlit simulator loads and resets the verified baseline", async ({ page }) => {
  await page.goto("http://127.0.0.1:8501/simulator");
  const orders = page.getByRole("spinbutton", { name: "Exact orders" });
  await expect(orders).toBeVisible({ timeout: 30000 });
  const baseline = await orders.inputValue();
  expect(Number(baseline)).toBeCloseTo(29343 / 896, 2);
  await orders.fill("52");
  await orders.press("Enter");
  await expect(page.getByRole("slider", { name: "Orders per store-night" })).toHaveValue("52");
  await page.getByRole("button", { name: "Reset to observed baseline" }).click();
  await expect(orders).toHaveValue(baseline);
  await expect(page.locator('[data-testid="stException"]')).toHaveCount(0);
});

test("API health and all five public downloads are available on the UI origin", async ({ request }) => {
  const health = await request.get("/api/health");
  expect(health.ok()).toBeTruthy();
  expect((await health.json()).status).toBe("ok");
  for (const key of ["report", "memo", "answers", "quality", "judgment"]) {
    const res = await request.get("/api/evidence/download/" + key);
    expect(res.status()).toBe(200);
    expect(res.headers()["content-disposition"]).toContain("attachment");
    const data = await res.body();
    expect(data.length).toBeGreaterThan(200);
    if (["report", "memo"].includes(key)) {
      expect(data.subarray(0, 5).toString()).toBe("%PDF-");
    }
  }
});
