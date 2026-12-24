import { useWorkspace } from "../app/workspace";
import { Page } from "../components/Page";
import { SkillDetail } from "../components/SkillDetail";
import { DemandChart } from "../charts/DemandChart";

export function SkillDemand() {
  const { current, rows, query, data, chooseSkill } = useWorkspace();
  const selected =
    rows.find((s) => s.id === (query.focus || data.defaultSkillId)) ?? rows[0];
  return (
    <Page
      path="/skill-demand"
      subtitle={current.length + " jobs · Each job counts once per skill"}
    >
      <div className="grid analysis">
        <section className="card">
          <div className="spread">
            <h2>Share of jobs by skill</h2>
            <span className="meta">{rows.length} skills</span>
          </div>
          {selected ? (
            <DemandChart
              ranked={rows}
              total={current.length}
              select={(s) => chooseSkill(s.id)}
              selected={selected}
            />
          ) : (
            <p className="empty">No skills in these jobs.</p>
          )}
        </section>
        {selected && <SkillDetail selected={selected} />}
      </div>
    </Page>
  );
}
