import { test, expect } from "@playwright/test";

for (const fallback of [true, false]) {
  test(
    fallback ? "Streamlit baseline" : "React measurements",
    async ({ page }) => {
      test.setTimeout(120000);
      const url = fallback ? "http://127.0.0.1:8501" : "/";
      await page.goto(url);
      await page.waitForSelector(
        fallback
          ? ".st-key-city_profitability .barlayer path"
          : ".cities canvas",
      );
      const load = await page.evaluate(() => performance.now());
      const timings: number[] = [],
        units: number[] = [];
      async function select(city: string) {
        if (fallback) {
          await page.locator('.st-key-overview_city [role="combobox"]').click();
          await page.getByRole("option", { name: city, exact: true }).waitFor();
        }
        if (!fallback) {
          await page
            .getByRole("combobox", { name: "City", exact: true })
            .click();
          await page.getByRole("option", { name: city, exact: true }).waitFor();
        }
        return page.evaluate(
          async ({ fallback, city }) => {
            const start = performance.now(),
              prev = document.querySelector(".lead")?.textContent;
            if (fallback)
              [...document.querySelectorAll<HTMLElement>("[role=option]")]
                .find((x) => x.innerText.trim() === city)!
                .click();
            else {
              const option = [
                ...document.querySelectorAll<HTMLElement>(".option"),
              ].find((o) => o.textContent === city)!;
              option.focus();
              option.dispatchEvent(
                new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
              );
            }
            while (
              fallback
                ? !document
                    .querySelector<HTMLElement>(".no-scope-line")
                    ?.innerText.includes(city)
                : document.querySelector(".lead")?.textContent === prev
            ) {
              if (performance.now() - start > 10000)
                throw Error("No city change");
              await new Promise(requestAnimationFrame);
            }
            await new Promise(requestAnimationFrame);
            return Math.round(performance.now() - start);
          },
          { fallback, city },
        );
      }
      const first = await select("Bengaluru");
      for (const c of [
        "All cities",
        "Bengaluru",
        "All cities",
        "Bengaluru",
        "All cities",
      ])
        timings.push(await select(c));
      // Streamlit can mount the new scope caption before replacing the previous receipt.
      if (fallback) {
        await expect(page.locator(".no-receipt-meta")).toContainText("29,343");
        await page.waitForTimeout(400);
      }
      for (const label of [
        "Total",
        "Per order",
        "Total",
        "Per order",
        "Total",
      ]) {
        if (fallback) await page.waitForTimeout(150);
        units.push(
          await page.evaluate(
            async ({ fallback, label }) => {
              const receipt = () =>
                document.querySelector(
                  fallback ? ".no-receipt-meta" : ".receipt .lines",
                )?.textContent;
              const prev = receipt();
              const b = [...document.querySelectorAll("button")].find(
                (x) => x.innerText.trim() === label,
              )!;
              const start = performance.now();
              b.click();
              while (
                fallback ? !receipt()?.includes(label) : receipt() === prev
              ) {
                if (performance.now() - start > 10000)
                  throw Error("No unit change");
                await new Promise(requestAnimationFrame);
              }
              await new Promise(requestAnimationFrame);
              return Math.round(performance.now() - start);
            },
            { fallback, label },
          ),
        );
      }
      console.log({ fallback, load, first, timings, units });
      if (!fallback) {
        const chart = page.locator(".cities .chart");
        await chart.evaluate((n) => n.scrollIntoView({ block: "center" }));
        const fps = await chart.evaluate(async (node) => {
          const rect = node.getBoundingClientRect(),
            t = performance.now();
          for (let i = 0; i < 120; i++) {
            await new Promise(requestAnimationFrame);
            node.dispatchEvent(
              new PointerEvent("pointermove", {
                clientX: rect.left + 150 + i * 2,
                clientY: rect.top + 30,
              }),
            );
          }
          return 120000 / (performance.now() - t);
        });
        console.log({ fps });
        await page.getByText("Explore break-even").click();
        await expect(page.locator(".outcome")).toBeVisible();
        const scenario = await page.evaluate(async () => {
          const input =
            document.querySelector<HTMLInputElement>("input[type=number]")!;
          const times = [];
          for (let n = 40; n < 45; n++) {
            const before = document.querySelector(".outcome p")!.textContent;
            const t = performance.now();
            Object.getOwnPropertyDescriptor(
              HTMLInputElement.prototype,
              "value",
            )!.set!.call(input, String(n));
            input.dispatchEvent(new Event("input", { bubbles: true }));
            while (
              document.querySelector(".outcome p")!.textContent === before ||
              document.querySelector(".outcome")!.getAttribute("aria-busy") ===
                "true"
            ) {
              if (performance.now() - t > 10000) throw Error("No result");
              await new Promise(requestAnimationFrame);
            }
            await new Promise(requestAnimationFrame);
            times.push(Math.round(performance.now() - t));
          }
          return times;
        });
        console.log({ scenario });
      }
    },
  );
}
