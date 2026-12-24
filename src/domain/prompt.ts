import { dateLabel } from "./dates";
import type { Filters } from "./filters";
import type { RankedSkill } from "./model";

export function buildPrompt(
  resumeName: string,
  filters: Filters & { days: number },
  asOf: string,
  total: number,
  rows: RankedSkill[],
  sample: boolean,
) {
  return [
    `Prioritize my ${resumeName} resume gaps using only the ${sample ? "sample " : ""}counts below. Keep the counts as provided. For each priority, distinguish missing evidence from a learning need and suggest one concrete project or resume edit. Never invent experience.`,
    "Resume: " + resumeName,
    [
      filters.city,
      filters.source,
      filters.role,
      `${filters.days} days to ${dateLabel(asOf)} ${asOf.slice(0, 4)}`,
      `${total} job records.`,
    ].join(" · "),
    ...rows.map(
      (row) =>
        `${row.name} — ${row.count} jobs — ${row.level}` +
        (row.level === "No evidence" ? "" : ". " + row.proof),
    ),
  ].join("\n");
}
