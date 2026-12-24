import { ChevronRight } from "lucide-react";
import { useWorkspace } from "../app/workspace";
import type { RankedSkill } from "../domain/model";
import { Badge } from "./Badge";
import { JobIdentity } from "./JobRow";

export function SkillDetail({
  selected,
  evidence = false,
}: {
  selected: RankedSkill;
  evidence?: boolean;
}) {
  const { ordered, current, chooseSkill, jobs, openJob } = useWorkspace();
  const related = ordered.filter((job) => job.skillIds.includes(selected.id));
  return (
    <section className="card detail" key={selected.id}>
      <div className="spread">
        <h2>{selected.name}</h2>
        <Badge level={selected.level} />
      </div>
      <p>
        {selected.count} of {current.length} jobs ·{" "}
        {Math.round((selected.count * 100) / current.length)}% demand
      </p>
      <h3>What employers ask for</h3>
      <p>{selected.need}</p>
      {evidence ? (
        <>
          <h3>Resume evidence</h3>
          <p>
            {selected.level === "No evidence"
              ? "No supporting example in this resume."
              : selected.proof}
          </p>
          <div className="callout">
            <h3>Next step</h3>
            <p>{selected.next}</p>
          </div>
        </>
      ) : (
        <button
          className="link"
          onClick={() => {
            chooseSkill(selected.id, "/resume-gaps");
          }}
        >
          Compare resume
          <ChevronRight />
        </button>
      )}
      <h3>Matching jobs</h3>
      {related.slice(0, evidence ? 2 : 4).map((j) => (
        <button key={j.id} className="related" onClick={() => openJob(j.id)}>
          <JobIdentity job={j} />
          <ChevronRight />
        </button>
      ))}
      <button
        className="btn primary wide"
        onClick={() => jobs({ skill: selected.id })}
      >
        View {related.length} matching {related.length === 1 ? "job" : "jobs"}
      </button>
    </section>
  );
}
