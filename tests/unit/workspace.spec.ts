import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { workspaceSchema, type Reviews } from "../../src/domain/model";
import {
  allFilters,
  filterOptions,
  readQuery,
  queryString,
} from "../../src/domain/filters";
import { dateLabel, windowDates } from "../../src/domain/dates";
import {
  activity,
  coverageCounts,
  filterJobs,
  matchingJobs,
  rankSkills,
} from "../../src/domain/selectors";
import { buildPrompt } from "../../src/domain/prompt";

const raw = JSON.parse(readFileSync("src/data/mock/workspace.json", "utf8"));
const data = workspaceSchema.parse(raw);
const reviews: Reviews = raw.reviews;
const dates = windowDates(data.asOf, 14);
const jobs = filterJobs(data.jobs, allFilters, dates);
const query = readQuery(new URLSearchParams(), data, filterOptions(data));

test("closed UTC date ranges include the anchor and roll across months", () => {
  expect(dates.map(dateLabel).slice(0, 2)).toEqual(["5 Dec", "6 Dec"]);
  expect(dates.at(-1)).toBe("2026-12-18");
  expect(windowDates("2026-01-01", 2)).toEqual(["2025-12-31", "2026-01-01"]);
  expect(filterJobs(data.jobs, query, windowDates(data.asOf, 7))).toHaveLength(
    85,
  );
  expect(filterJobs(data.jobs, query, windowDates(data.asOf, 30))).toHaveLength(
    243,
  );
});

test("daily chart totals equal every linked job queue", () => {
  expect(jobs).toHaveLength(143);
  const daily = activity(jobs, reviews, data.asOf, query.days);
  for (const day of daily) {
    const byDate = { ...query, date: day.date };
    expect(day.counts).toEqual([
      matchingJobs(jobs, reviews, byDate).length,
      matchingJobs(jobs, reviews, { ...byDate, fit: "Strong fit" }).length,
      matchingJobs(jobs, reviews, { ...byDate, view: "Shortlisted" }).length,
    ]);
  }
  expect(
    daily.find((d) => d.date === "2026-12-11")?.counts.slice(0, 2),
  ).toEqual([15, 7]);
  expect(
    matchingJobs(jobs, reviews, { ...query, fit: "Pending" }).every(
      (j) => j.score === null,
    ),
  ).toBe(true);
});

test("no inferred thresholds or review changes to stored scores", () => {
  const job = { ...jobs[0], score: 95, tier: "Possible fit" as const };
  expect(
    activity([job], { [job.id]: "Shortlisted" }, data.asOf, 1)[0].counts,
  ).toEqual([1, 0, 1]);
  expect(
    activity([job], { [job.id]: "Passed" }, data.asOf, 1)[0].counts,
  ).toEqual([1, 0, 0]);
  expect(job.score).toBe(95);
});

test("each job contributes once per skill and links to the same records", () => {
  const duplicate = { ...jobs[0], skillIds: ["docker", "docker"] };
  expect(rankSkills([duplicate], data.skills, "ai")[0].count).toBe(1);
  const ranked = rankSkills(jobs, data.skills, "ai");
  expect(coverageCounts(ranked)).toEqual([6, 3, 3]);
  expect(ranked.find((s) => s.id === "docker")?.count).toBe(56);
  for (const row of ranked) {
    const linked = matchingJobs(jobs, reviews, { ...query, skill: row.id });
    expect(linked).toHaveLength(row.count);
    expect(new Set(linked.map((j) => j.id))).toEqual(
      new Set(jobs.filter((j) => j.skillIds.includes(row.id)).map((j) => j.id)),
    );
  }
});

test("export uses the selected resume and the complete filtered population", () => {
  const filters = { ...query, city: "Pune" };
  const local = filterJobs(data.jobs, filters, dates);
  const rows = rankSkills(local, data.skills, "backend");
  const prompt = buildPrompt(
    "Backend engineering",
    filters,
    data.asOf,
    local.length,
    rows,
    true,
  );
  expect(prompt).toContain("34 job records.");
  expect(prompt).toContain("Docker — 13 jobs — Partial");
  expect(prompt).not.toContain("AI engineering");
  expect(prompt.split("\n")).toHaveLength(3 + rows.length);
});

test("URL query round trips valid state and recovers from stale links", () => {
  const parse = (search: string) =>
    readQuery(new URLSearchParams(search), data, filterOptions(data));
  expect(queryString(query)).toBe("");
  const selection = {
    ...query,
    city: "Pune",
    resume: "backend",
    level: "No evidence" as const,
    skill: "ci-cd",
    q: "AI +",
    limit: 24,
  };
  expect(parse(queryString(selection))).toEqual(selection);
  expect(
    parse(
      "days=-1&role=unknown&limit=-1&view=unknown&date=1999-01-01&focus=missing",
    ),
  ).toEqual(query);
});

test("invalid snapshots are rejected at the data boundary", () => {
  expect(
    workspaceSchema.safeParse({ ...data, jobs: [jobs[0], jobs[0]] }).success,
  ).toBe(false);
  expect(
    workspaceSchema.safeParse({
      ...data,
      jobs: [{ ...jobs[0], skillIds: ["missing"] }],
    }).success,
  ).toBe(false);
  expect(workspaceSchema.safeParse({ ...data, resumes: [] }).success).toBe(
    false,
  );
  expect(
    workspaceSchema.safeParse({
      ...data,
      jobs: [{ ...jobs[0], score: "partial" }],
    }).success,
  ).toBe(false);
});
