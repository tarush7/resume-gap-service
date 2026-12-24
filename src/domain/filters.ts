import { decisions, levels, tiers, type Workspace } from "./model";
import { windowDates } from "./dates";

export const filterKeys = ["city", "source", "role"] as const;
export const allFilters = {
  city: "All locations",
  source: "All sources",
  role: "All roles",
};
export type Filters = typeof allFilters;
export const periods = [7, 14, 30] as const;
export const jobViews = ["All jobs", "To review", ...decisions] as const;
export const fits = ["All fit levels", ...tiers] as const;
export const sorts = ["Highest fit", "Newest first"] as const;
export const evidenceOptions = ["All evidence", ...levels] as const;
export const pageSize = 12;

export const defaultQueue = {
  view: jobViews[0],
  fit: fits[0],
  q: "",
  sort: sorts[0],
  date: "",
  skill: "",
  limit: pageSize,
};
export const defaultFilters = {
  ...allFilters,
  days: 14,
  ...defaultQueue,
  level: evidenceOptions[0],
};
export const defaults = {
  ...defaultFilters,
  mode: "line",
  resume: "",
  focus: "",
  job: "",
};

function choice<T extends string>(
  value: string | null,
  choices: readonly T[],
): T {
  return choices.find((item) => item === value) ?? choices[0];
}

export function filterOptions(data: Workspace) {
  return {
    role: [allFilters.role, ...new Set(data.jobs.map((j) => j.title).sort())],
    city: [allFilters.city, ...data.locations],
    source: [allFilters.source, ...data.sources],
  };
}

export function readQuery(
  params: URLSearchParams,
  data: Workspace,
  options: ReturnType<typeof filterOptions>,
) {
  const days =
    periods.find((n) => n === Number(params.get("days"))) ?? defaults.days;
  const limit = Number(params.get("limit"));
  const skillIds = ["", ...data.skills.map((s) => s.id)];
  return {
    city: choice(params.get("city"), options.city),
    source: choice(params.get("source"), options.source),
    role: choice(params.get("role"), options.role),
    days,
    mode: choice(params.get("mode"), ["line", "bar"] as const),
    resume: choice(params.get("resume"), [
      "",
      ...data.resumes.map((r) => r.id),
    ]),
    level: choice(params.get("level"), evidenceOptions),
    focus: choice(params.get("focus"), skillIds),
    job: params.get("job") ?? "",
    view: choice(params.get("view"), jobViews),
    fit: choice(params.get("fit"), fits),
    q: params.get("q") ?? "",
    sort: choice(params.get("sort"), sorts),
    date: choice(params.get("date"), ["", ...windowDates(data.asOf, days)]),
    skill: choice(params.get("skill"), skillIds),
    limit:
      Number.isSafeInteger(limit) && limit >= pageSize && limit % pageSize === 0
        ? limit
        : pageSize,
  };
}
export type Query = ReturnType<typeof readQuery>;

export function queryString(query: Query) {
  const params = new URLSearchParams();
  for (const key of Object.keys(defaults) as (keyof Query)[]) {
    if (query[key] !== defaults[key]) params.set(key, String(query[key]));
  }
  return params.size ? "?" + params.toString() : "";
}
