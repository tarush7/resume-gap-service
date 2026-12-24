import { test, expect } from "@playwright/test";

test("loading, rejected requests, invalid payload and retry", async ({
  page,
}) => {
  let release!: () => void;
  const blocked = new Promise<void>((resolve) => {
    release = resolve;
  });
  let failure: "network" | "invalid" | "none" = "network";
  await page.route(/workspace[^/]*\.json/, async (route) => {
    if (route.request().resourceType() !== "fetch") return route.continue();
    if (failure === "network") {
      await blocked;
      return route.fulfill({ status: 503, body: "Unavailable" });
    }
    if (failure === "invalid") return route.fulfill({ json: { jobs: [] } });
    return route.continue();
  });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("status")).toHaveText("Loading workspace…");
  release();
  await expect(page.getByRole("alert")).toBeVisible();
  failure = "invalid";
  await page.getByText("Retry").click();
  await expect(page.getByRole("alert")).toBeVisible();
  failure = "none";
  await page.getByText("Retry").click();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "17"]);
});

test("no matching records and empty evidence have working recovery actions", async ({
  page,
}) => {
  await page.goto("/?role=AI+Engineer&city=Pune&source=Naukri&days=7");
  await expect(page.getByText("No matching jobs")).toBeVisible();
  await page.getByText("Reset filters").click();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "17"]);
  await page.goto(
    "/resume-gaps?role=AI+Engineer&city=Pune&source=LinkedIn&days=7&level=No+evidence",
  );
  await expect(page.getByText("No skills in this group.")).toBeVisible();
  await page.getByText("Show all", { exact: true }).click();
  await expect(page.locator(".evidence button")).toHaveCount(6);
});

test("unavailable local storage keeps the session usable", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "localStorage", {
      get: () => {
        throw new Error("Disabled");
      },
    });
  });
  await page.goto("/");
  await page.locator(".job .icon").first().click();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "18"]);
  await page.locator(".stats button").last().click();
  await expect(page.locator(".title p")).toHaveText("18 matching jobs");
  await page.getByText("Sample data").click();
  await page.getByText("Reset sample workspace").click();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "17"]);
});

test("phone resize, chart selection, auto-scroll and sticky drawer actions", async ({
  page,
}, info) => {
  await page.goto("/");
  const chart = page.locator(".activity .chart");
  await expect(chart.locator("canvas")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() =>
      chart.evaluate(
        (el) => el.clientWidth === el.querySelector("canvas")?.clientWidth,
      ),
    )
    .toBe(true);
  await page.waitForTimeout(650);
  const box = await chart.boundingBox();
  if (!box) throw new Error("Activity chart missing");
  await chart.click({
    position: {
      x: 32 + (6 * (box.width - 54)) / 13,
      y: 12 + (box.height - 44) / 4,
    },
  });
  await expect(page.locator(".title p")).toHaveText("15 matching jobs");
  await page.getByRole("link", { name: "Overview" }).click();
  await page.locator(".mini button").filter({ hasText: "Docker" }).click();
  await expect(page.locator(".detail h2")).toHaveText("Docker");
  await expect(page.locator(".detail h2")).toBeInViewport();
  await page.locator(".related").first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.locator(".sticky")).toBeInViewport();
  await expect
    .poll(() => dialog.evaluate((d) => d.scrollWidth === d.clientWidth))
    .toBe(true);
  await page.waitForTimeout(300);
  await page.screenshot({ path: info.outputPath("phone-drawer.png") });
  await dialog.getByText("View sample posting").click();
  await dialog.locator("li").last().scrollIntoViewIfNeeded();
  await expect(dialog.locator(".sticky")).toBeInViewport();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".detail h2")).toHaveText("Docker");
  await page.getByText("Compare resume").click();
  await expect(page.locator(".detail h2")).toBeInViewport();
  await expect(page.locator(".evidence .picked strong")).toHaveText("Docker");
  expect(await page.pageErrors()).toEqual([]);
});

test("deep links to drawer and invalid URLs recover cleanly", async ({
  page,
}) => {
  await page.goto("/jobs?job=0");
  await expect(page.getByRole("dialog")).toContainText("Orbit Labs");
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page).toHaveURL(/\/jobs$/);
  await page.goto("/not-a-page");
  await expect(page.locator("h1")).toHaveText("Overview");
});
