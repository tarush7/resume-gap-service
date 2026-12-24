import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { PNG } from "pngjs";

const approved = pathToFileURL(resolve("reference/approved.html")).href;

async function capture(page: Page, title: string, path: string) {
  await page.locator("nav").getByText(title, { exact: true }).click();
  await page.mouse.move(0, 0);
  await expect(page.locator("h1")).toHaveText(title);
  if (title === "Overview") await expect(page.locator("canvas")).toHaveCount(2);
  if (title === "Skill demand")
    await expect(page.locator("canvas")).toHaveCount(1);
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  // ECharts animates on requestAnimationFrame independently of CSS transitions.
  await page.waitForTimeout(750);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    page.viewportSize()!.width,
  );
  return PNG.sync.read(
    await page.screenshot({ path, fullPage: true, animations: "disabled" }),
  );
}

function difference(a: PNG, b: PNG) {
  expect([a.width, a.height]).toEqual([b.width, b.height]);
  let changed = 0;
  for (let i = 0; i < a.data.length; i += 4) {
    if (
      Math.abs(a.data[i] - b.data[i]) > 16 ||
      Math.abs(a.data[i + 1] - b.data[i + 1]) > 16 ||
      Math.abs(a.data[i + 2] - b.data[i + 2]) > 16
    )
      changed++;
  }
  return changed / (a.width * a.height);
}

for (const viewport of [
  { width: 1440, height: 1080 },
  { width: 390, height: 844 },
]) {
  test(
    "approved design at " + viewport.width + "px",
    async ({ page, context }, info) => {
      const original = await context.newPage();
      for (const p of [original, page]) await p.setViewportSize(viewport);
      await original.goto(approved);
      await page.goto("/");
      for (const title of ["Overview", "Jobs", "Skill demand", "Resume gaps"]) {
        const expected = await capture(
          original,
          title,
          info.outputPath(title + "-approved.png"),
        );
        const actual = await capture(
          page,
          title,
          info.outputPath(title + "-app.png"),
        );
        const ratio = difference(actual, expected);
        console.log(
          viewport.width,
          title,
          (ratio * 100).toFixed(4) + "% changed pixels",
        );
        expect.soft(ratio, title).toBeLessThan(0.002);
      }
      expect(await page.pageErrors()).toEqual([]);
    },
  );
}
