import { useState } from "react";
import { FileText, Copy, ChevronRight } from "lucide-react";
import { useWorkspace } from "../app/workspace";
import { Page } from "../components/Page";
import { Drop } from "../components/Controls";
import { Badge } from "../components/Badge";
import { SkillDetail } from "../components/SkillDetail";
import { PromptDialog } from "../components/PromptDialog";
import { evidenceOptions } from "../domain/filters";

export function ResumeGaps() {
  const { data, current, rows, resume, query, update, chooseSkill } =
    useWorkspace();
  const [prompt, setPrompt] = useState(false);
  const filteredRows = rows.filter(
    (s) => query.level === "All evidence" || s.level === query.level,
  );
  const selected =
    filteredRows.find((s) => s.id === (query.focus || data.defaultSkillId)) ??
    filteredRows[0];
  const versions = data.resumes.map((r) => r.name + " resume");
  return (
    <Page
      path="/resume-gaps"
      subtitle={current.length + " jobs compared with your selected resume"}
    >
      <div className="tools gaptools">
        <Drop
          icon={FileText}
          label="Resume version"
          value={resume.name + " resume"}
          items={versions}
          set={(value) =>
            update({
              resume: data.resumes[versions.indexOf(value)].id,
              level: "All evidence",
            })
          }
        />
        <Drop
          label="Evidence level"
          value={query.level}
          items={evidenceOptions}
          set={(level) => update({ level })}
        />
        <button className="btn primary" onClick={() => setPrompt(true)}>
          <Copy />
          Export prompt
        </button>
      </div>
      <div className="grid analysis">
        <section className="card">
          <div className="spread">
            <h2>Resume evidence</h2>
            <span className="meta">{filteredRows.length} skills</span>
          </div>
          {selected ? (
            <div className="evidence">
              {filteredRows.map((s) => (
                <button
                  key={s.id}
                  aria-pressed={s.id === selected.id}
                  onClick={() => chooseSkill(s.id)}
                  className={s.id === selected.id ? "picked" : ""}
                >
                  <strong>{s.name}</strong>
                  <span>
                    {s.count} of {current.length} jobs
                  </span>
                  <Badge level={s.level} />
                  <ChevronRight />
                </button>
              ))}
            </div>
          ) : (
            <div className="empty">
              No skills in this group.
              <button
                className="btn"
                onClick={() => update({ level: "All evidence" })}
              >
                Show all
              </button>
            </div>
          )}
        </section>

        {selected && <SkillDetail selected={selected} evidence />}
      </div>
      {prompt && <PromptDialog close={() => setPrompt(false)} />}
    </Page>
  );
}
