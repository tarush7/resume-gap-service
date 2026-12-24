import { windowDates } from "./dates";
import {
  allFilters,
  fits,
  jobViews,
  sorts,
  type Filters,
  type Query,
} from "./filters";
import {
  levels,
  type DailyActivity,
  type Job,
  type RankedSkill,
  type Reviews,
  type Skill,
} from "./model";

export function filterJobs(jobs: Job[], filters: Filters, dates: string[]) {
  const { city, source, role } = filters;
  return jobs.filter(
    (job) =>
      job.discoveredOn >= dates[0] &&
      job.discoveredOn <= dates[dates.length - 1] &&
      (city === allFilters.city || job.city === city) &&
      (role === allFilters.role || job.title === role) &&
      (source === allFilters.source || job.source === source),
  );
}

export function highestFit(jobs: Job[]) {
  return [...jobs].sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
}

export function activity(
  jobs: Job[],
  reviews: Reviews,
  asOf: string,
  days: number,
) {
  const daily: DailyActivity[] = windowDates(asOf, days).map((date) => ({
    date,
    counts: [0, 0, 0],
  }));
  const byDate = new Map(daily.map((day) => [day.date, day]));
  for (const job of jobs) {
    const day = byDate.get(job.discoveredOn);
    if (!day) continue;
    day.counts[0]++;
    if (job.tier === "Strong fit") day.counts[1]++;
    if (reviews[job.id] === "Shortlisted") day.counts[2]++;
  }
  return daily;
}

export function rankSkills(
  jobs: Job[],
  skills: Skill[],
  resumeId: string,
): RankedSkill[] {
  // Repeated requirements on one posting contribute only one mention.
  const counts = new Map<string, number>();
  for (const job of jobs) {
    for (const id of new Set(job.skillIds))
      counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  return skills
    .map((skill) => ({
      ...skill,
      ...skill.evidence[resumeId],
      count: counts.get(skill.id) ?? 0,
    }))
    .filter((skill) => skill.count > 0)
    .sort((a, b) => b.count - a.count);
}

export function coverageCounts(rows: RankedSkill[]) {
  return levels.map(
    (level) => rows.filter((row) => row.level === level).length,
  );
}

export function matchingJobs(jobs: Job[], reviews: Reviews, query: Query) {
  const { view, fit, date, skill, sort } = query;
  const search = query.q.toLowerCase().trim();
  const matches = jobs.filter(
    (job) =>
      (view === jobViews[0] || (reviews[job.id] ?? "To review") === view) &&
      (fit === fits[0] || job.tier === fit) &&
      (!date || job.discoveredOn === date) &&
      (!skill || job.skillIds.includes(skill)) &&
      (job.title + " " + job.company).toLowerCase().includes(search),
  );
  return sort === sorts[0]
    ? highestFit(matches)
    : matches.sort((a, b) => b.discoveredOn.localeCompare(a.discoveredOn));
}
