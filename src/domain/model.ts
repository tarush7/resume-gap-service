import { z } from "zod";

export const levels = ["Found", "Partial", "No evidence"] as const;
export const tiers = [
  "Strong fit",
  "Possible fit",
  "Low fit",
  "Pending",
] as const;
export const decisions = ["Shortlisted", "Passed"] as const;
export type Decision = (typeof decisions)[number];
export type Reviews = Partial<Record<string, Decision>>;
export type Level = (typeof levels)[number];

const id = z.string().min(1);
function uniqueIds(records: { id: string }[]) {
  return new Set(records.map((record) => record.id)).size === records.length;
}
const skillSchema = z.object({
  id,
  name: z.string(),
  need: z.string(),
  next: z.string(),
  evidence: z.record(
    id,
    z.object({ level: z.enum(levels), proof: z.string() }),
  ),
});
const jobSchema = z.object({
  id,
  company: z.string(),
  logo: z.number().int().min(0).max(5),
  title: z.string(),
  focus: z.string(),
  discoveredOn: z.iso.date(),
  city: z.string(),
  source: z.string(),
  score: z.number().min(0).max(100).nullable(),
  tier: z.enum(tiers),
  skillIds: z.array(id),
});

export const workspaceSchema = z
  .object({
    asOf: z.iso.date(),
    resumes: z
      .array(z.object({ id, name: z.string() }))
      .min(1)
      .refine(uniqueIds),
    evaluationResumeId: id,
    locations: z.array(z.string()),
    sources: z.array(z.string()),
    defaultSkillId: id.optional(),
    skills: z.array(skillSchema).refine(uniqueIds),
    jobs: z.array(jobSchema).refine(uniqueIds),
  })
  .refine(
    (data) =>
      data.resumes.some((r) => r.id === data.evaluationResumeId) &&
      data.skills.every((s) =>
        data.resumes.every((r) => Object.hasOwn(s.evidence, r.id)),
      ),
    "Missing resume or evidence",
  )
  .refine((data) => {
    const skillIds = new Set(data.skills.map((s) => s.id));
    return data.jobs.every((job) =>
      job.skillIds.every((id) => skillIds.has(id)),
    );
  }, "Unknown skill on job");

export type Workspace = z.infer<typeof workspaceSchema>;
export type Skill = z.infer<typeof skillSchema>;
export type Job = z.infer<typeof jobSchema>;
export type RankedSkill = Skill & {
  count: number;
  level: Level;
  proof: string;
};
export type DailyActivity = { date: string; counts: [number, number, number] };
