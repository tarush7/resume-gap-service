import { ChartSpline, ChartColumn, ChevronRight } from "lucide-react";
import { useWorkspace } from "../app/workspace";
import { Link } from "react-router-dom";
import { Page } from "../components/Page";
import { JobRow } from "../components/JobRow";
import { IconButton } from "../components/Controls";
import { Activity } from "../charts/Activity";
import { Coverage } from "../charts/Coverage";
import { colors } from "../charts/theme";
import { levels } from "../domain/model";
import { activity, coverageCounts } from "../domain/selectors";

function Dot({ i }: { i: number }) {
  return <i style={{ background: colors[i] }} />;
}

export function Overview() {
  const { current, evaluationResume } = useWorkspace();
  return (
    <Page
      path="/"
      subtitle={
        evaluationResume.name + " · " + current.length + " jobs discovered"
      }
    >
      <div className="grid">
        <JobActivity />
        <ResumeCoverage />
        <TopMatches />
        <TopSkills />
      </div>
    </Page>
  );
}

function JobActivity() {
  const { query, update, current, reviews, data, jobs } = useWorkspace();
  const { mode, days } = query;
  const daily = activity(current, reviews, data.asOf, days);
  return (
    <section className="card activity">
      <div className="spread">
        <h2>Job activity</h2>
        <div className="switch">
          <IconButton
            title="Line chart"
            active={mode === "line"}
            onClick={() => update({ mode: "line" })}
          >
            <ChartSpline />
          </IconButton>
          <IconButton
            title="Bar chart"
            active={mode === "bar"}
            onClick={() => update({ mode: "bar" })}
          >
            <ChartColumn />
          </IconButton>
        </div>
      </div>
      <div className="stats">
        {["Discovered", "Strong fit", "Shortlisted"].map((name, i) => (
          <button key={name} onClick={() => jobs({ metric: i })}>
            <span>
              <Dot i={i} />
              {name}
            </span>
            <b>{daily.reduce((n, d) => n + d.counts[i], 0)}</b>
          </button>
        ))}
      </div>
      <Activity
        mode={mode}
        daily={daily}
        onSelect={(date, metric) => jobs({ date, metric })}
      />
    </section>
  );
}

function ResumeCoverage() {
  const { rows, gaps } = useWorkspace();
  const counts = coverageCounts(rows);
  return (
    <section className="card coverage">
      <div className="spread">
        <h2>Resume coverage</h2>
        <button className="link" onClick={() => gaps()}>
          View gaps
          <ChevronRight />
        </button>
      </div>
      {rows.length ? (
        <Coverage counts={counts} onSelect={gaps} />
      ) : (
        <p className="empty">No skills in these jobs.</p>
      )}
      <div className="legend">
        {levels.map((name, i) => (
          <button key={name} onClick={() => gaps(name)}>
            <Dot i={i} />
            {name}
            <strong>{counts[i]}</strong>
            <span>{Math.round((100 * counts[i]) / (rows.length || 1))}%</span>
          </button>
        ))}
      </div>
    </section>
  );
}

function TopMatches() {
  const { ordered, reviews, jobs } = useWorkspace();
  const top = ordered
    .filter((job) => reviews[job.id] !== "Passed" && job.score !== null)
    .slice(0, 5);
  return (
    <section className="card">
      <div className="spread">
        <h2>Top matches</h2>
        <button className="link" onClick={() => jobs()}>
          View jobs
          <ChevronRight />
        </button>
      </div>
      <div className="joblist">
        {top.length ? (
          top.map((j) => <JobRow key={j.id} job={j} />)
        ) : (
          <p>No active scored jobs.</p>
        )}
      </div>
    </section>
  );
}

function TopSkills() {
  const { rows, current, chooseSkill, href } = useWorkspace();
  return (
    <section className="card">
      <div className="spread">
        <h2>Top skills</h2>
        <Link className="link" to={href("/skill-demand")}>
          View all
          <ChevronRight />
        </Link>
      </div>
      <div className="mini">
        {rows.slice(0, 6).map((s) => (
          <button
            key={s.id}
            onClick={() => {
              chooseSkill(s.id, "/skill-demand");
            }}
          >
            <span>{s.name}</span>
            <div>
              <i
                style={{
                  width: (s.count * 100) / current.length + "%",
                }}
              />
            </div>
            <strong>{Math.round((s.count * 100) / current.length)}%</strong>
          </button>
        ))}
      </div>
    </section>
  );
}
