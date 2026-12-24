import { test, expect, type Page, type Locator } from "@playwright/test";
import { readFile } from "node:fs/promises";

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
const link = (page: Page, name: string) =>
  page.getByRole("link", { name, exact: true });
const title = (page: Page) => page.locator(".title p");

async function reset(page: Page) {
  await button(page, "Sample data").click();
  await button(page, "Reset sample workspace").click();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "17"]);
}

async function chartBox(chart: Locator) {
  await expect(chart.locator("canvas")).toBeVisible();
  await chart.scrollIntoViewIfNeeded();
  await chart.page().waitForTimeout(600);
  const box = await chart.boundingBox();
  if (!box) throw new Error("Missing chart");
  return box;
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await reset(page);
});

test.afterEach(async ({ page }) => {
  expect(await page.pageErrors()).toEqual([]);
});

test("line and grouped bar tooltips open daily queues", async ({ page }) => {
  const chart = page.locator(".activity .chart");
  const { width, height } = await chartBox(chart);
  // 11 Dec is the seventh point, the axis spans 0–20 jobs.
  const line = { x: 32 + (6 * (width - 54)) / 13, y: 12 + (height - 44) / 4 };
  await chart.hover({ position: line });
  await expect(chart).toContainText("11 Dec");
  await expect(chart).toContainText("15");
  await chart.click({ position: line });
  await expect(title(page)).toHaveText("15 matching jobs");
  await expect(page).toHaveURL(/\/jobs\?date=2026-12-11/);
  await page.reload();
  await expect(button(page, "11 Dec")).toBeVisible();
  await button(page, "Show more jobs").click();
  await expect(page.locator(".job")).toHaveCount(15);
  await button(page, "11 Dec").click();
  await expect(title(page)).toHaveText("143 matching jobs");

  await link(page, "Overview").click();
  await button(page, "Bar chart").click();
  await chartBox(chart);
  const bar = {
    x: 32 + (6.5 * (width - 54)) / 14,
    y: 12 + 0.8 * (height - 44),
  };
  await chart.hover({ position: bar });
  await expect(chart).toContainText("11 Dec");
  await chart.click({ position: bar });
  await expect(title(page)).toHaveText("7 matching jobs");
  await expect(page.getByLabel("Filter by fit")).toHaveValue("Strong fit");
  await page.goBack();
  await expect(button(page, "Bar chart")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await button(page, "Line chart").click();
  await page.locator(".stats button").nth(1).click();
  await expect(title(page)).toHaveText("57 matching jobs");
});

test("coverage ring and legend filter resume evidence", async ({ page }) => {
  const chart = page.locator(".coverage .chart");
  const { width, height } = await chartBox(chart);
  const segment = { x: width / 2 - 52, y: height / 2 - 52 };
  await chart.hover({ position: segment });
  await expect(chart).toContainText("No evidence · 3 skills");
  await chart.click({ position: segment });
  await expect(page.getByLabel("Evidence level")).toHaveValue("No evidence");
  await expect(page.locator(".evidence strong")).toHaveText([
    "Docker",
    "AWS",
    "CI/CD",
  ]);
  await page.locator(".evidence button").last().click();
  await expect(page.locator(".detail h2")).toHaveText("CI/CD");
  await page
    .getByLabel("Resume version")
    .selectOption("Backend engineering resume");
  await expect(page.getByLabel("Evidence level")).toHaveValue("All evidence");
  await link(page, "Overview").click();
  await page.locator(".legend button").nth(1).click();
  await expect(page.getByLabel("Resume version")).toHaveValue(
    "Backend engineering resume",
  );
  await expect(page.locator(".evidence strong")).toHaveText([
    "Docker",
    "Embeddings",
    "CI/CD",
  ]);
});

test("Docker bar, related drawer and link to all 56 jobs", async ({ page }) => {
  await link(page, "Skill demand").click();
  const chart = page.locator(".analysis .chart");
  const { height } = await chartBox(chart);
  const docker = { x: 156, y: 6 + ((height - 12) * 4.5) / 12 };
  await chart.hover({ position: docker });
  await expect(chart).toContainText("Docker · 56 of 143 jobs");
  await chart.click({ position: docker });
  await expect(page.locator(".detail h2")).toHaveText("Docker");
  await expect(page.locator(".detail")).toContainText(
    "56 of 143 jobs · 39% demand",
  );
  await page.locator(".related").first().click();
  await expect(
    page.locator(".req strong").getByText("Docker", { exact: true }),
  ).toBeVisible();
  await page.goBack();
  await expect(page.locator("dialog")).toHaveCount(0);
  await button(page, "Compare resume").click();
  await expect(page.locator(".evidence .picked strong")).toHaveText("Docker");
  await button(page, "View 56 matching jobs").click();
  await expect(title(page)).toHaveText("56 matching jobs");
  await expect(button(page, "Docker")).toBeVisible();
  for (let i = 0; i < 4; i++) await button(page, "Show more jobs").click();
  await expect(page.locator(".job")).toHaveCount(56);
  await button(page, "Docker").click();
  await expect(title(page)).toHaveText("143 matching jobs");
});

test("bookmark, pass, undo and reset survive browser navigation and reload", async ({
  page,
}) => {
  const orbit = page.locator(".job").filter({ hasText: "Orbit Labs" }).first();
  await orbit.locator(".icon").click();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "18"]);
  await page.reload();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "18"]);
  await page.locator(".stats button").last().click();
  await expect(title(page)).toHaveText("18 matching jobs");
  await orbit.locator(".row").click();
  await expect(page.getByRole("dialog")).toContainText("96% match");
  await button(page, "View sample posting").click();
  await expect(page.locator("dialog section")).toContainText(
    "AI Engineer at Orbit Labs",
  );
  await button(page, "Hide sample posting").click();
  await button(page, "Pass").click();
  await page.keyboard.press("Escape");
  await expect(title(page)).toHaveText("17 matching jobs");
  await page.reload();
  await button(page, "Passed").click();
  await expect(orbit.locator(".score")).toHaveText("96%");
  await orbit.locator(".row").click();
  await button(page, "Undo pass").click();
  await button(page, "Shortlist").click();
  await button(page, "Close").click();
  await button(page, "Shortlisted").click();
  await expect(title(page)).toHaveText("18 matching jobs");
  await reset(page);
  await page.reload();
  await expect(page.locator(".stats b")).toHaveText(["143", "57", "17"]);
});

test("shared filters and backend resume produce verified prompt text, clipboard and file", async ({
  page,
  context,
}) => {
  await button(page, "Filters").click();
  await page.getByLabel("city").selectOption("Pune");
  await button(page, "Apply filters").click();
  await expect(title(page)).toContainText("34 jobs discovered");
  await link(page, "Jobs").click();
  await expect(title(page)).toHaveText("34 matching jobs");
  await link(page, "Skill demand").click();
  await expect(title(page)).toContainText("34 jobs");
  await link(page, "Resume gaps").click();
  await page
    .getByLabel("Resume version")
    .selectOption("Backend engineering resume");
  await page.getByLabel("Evidence level").selectOption("No evidence");
  await button(page, "Export prompt").click();
  const content = await page.locator("textarea").inputValue();
  expect(content).toContain("Prioritize my Backend engineering resume gaps");
  expect(content).toContain(
    "Pune · All sources · All roles · 14 days to 18 Dec 2026 · 34 job records.",
  );
  expect(content).toContain("Docker — 13 jobs — Partial");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await button(page, "Copy prompt").click();
  await expect(page.getByRole("status")).toHaveText("Copied");
  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  expect(clipboard.replaceAll("\r\n", "\n")).toBe(content);
  const download = page.waitForEvent("download");
  await link(page, "Download").click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("ascend-gap-prompt.txt");
  expect(await readFile(await file.path(), "utf8")).toBe(content);
  await button(page, "Close").click();
  await button(page, "Pune").click();
  await expect(title(page)).toContainText("143 jobs");
});

test("search, fit, sorting, review tabs and shared period", async ({
  page,
}) => {
  await button(page, "View jobs").click();
  await button(page, "To review").click();
  await page.getByLabel("Search jobs").pressSequentially("orbit");
  await expect(page.getByLabel("Search jobs")).toHaveValue("orbit");
  await expect(page.locator(".identity span").first()).toContainText(
    "Orbit Labs",
  );
  await page.getByLabel("Search jobs").fill("impossible search phrase");
  await expect(page.getByText("No matching jobs")).toBeVisible();
  await button(page, "Reset filters").click();
  await page.getByLabel("Filter by fit").selectOption("Pending");
  await expect(page.locator(".job")).toHaveCount(3);
  await page.getByLabel("Filter by fit").selectOption("All fit levels");
  await page.getByLabel("Sort jobs").selectOption("Newest first");
  await expect(page.locator(".origin span")).toHaveText(
    Array(12).fill("18 Dec"),
  );
  await page.getByLabel("Discovery period").selectOption("Last 7 days");
  await expect(title(page)).toHaveText("85 matching jobs");
  await link(page, "Overview").click();
  await expect(title(page)).toContainText("85 jobs");
  await page.getByLabel("Discovery period").selectOption("Last 30 days");
  await expect(title(page)).toContainText("243 jobs");
  await button(page, "Filters").click();
  await page.getByLabel("role", { exact: true }).selectOption("AI Engineer");
  await page.getByLabel("source", { exact: true }).selectOption("Indeed");
  await button(page, "Apply filters").click();
  await link(page, "Skill demand").click();
  await expect(page.getByLabel("Discovery period")).toHaveValue("Last 30 days");
  await expect(page.locator(".chip")).toHaveText(["Indeed", "AI Engineer"]);
  await button(page, "Filters (2)").click();
  await button(page, "Clear filters").click();
  await button(page, "Apply filters").click();
  await expect(title(page)).toContainText("243 jobs");
});
