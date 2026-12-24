import { Search, X } from "lucide-react";
import { useWorkspace } from "../app/workspace";
import { Page, EmptyJobs } from "../components/Page";
import { Drop } from "../components/Controls";
import { JobRow } from "../components/JobRow";
import { dateLabel } from "../domain/dates";
import { fits, sorts, jobViews, pageSize, type Query } from "../domain/filters";
import { matchingJobs } from "../domain/selectors";

export function Jobs() {
  const { query, update, current, reviews, data } = useWorkspace();
  const { date, fit, view, sort, limit, q } = query;
  const skill = data.skills.find((s) => s.id === query.skill);
  const filtered = matchingJobs(current, reviews, query);
  const change = (patch: Partial<Query>) =>
    update({ ...patch, limit: pageSize });
  return (
    <Page path="/jobs" subtitle={filtered.length + " matching jobs"}>
      <section className="card">
        <div className="tools">
          <div className="search">
            <Search />
            <input
              type="search"
              aria-label="Search jobs"
              placeholder="Search role or company"
              value={q}
              onChange={(e) => change({ q: e.target.value })}
            />
          </div>
          <Drop
            label="Filter by fit"
            items={fits}
            value={fit}
            set={(fit) => change({ fit })}
          />
          <Drop
            label="Sort jobs"
            items={sorts}
            value={sort}
            set={(sort) => change({ sort })}
          />
        </div>
        <div className="subnav">
          {jobViews.map((name) => (
            <button
              key={name}
              aria-pressed={view === name}
              onClick={() => change({ view: name })}
              className={view === name ? "selected" : ""}
            >
              {name}
            </button>
          ))}
        </div>
        <div className="chips">
          {date && (
            <button className="chip" onClick={() => change({ date: "" })}>
              {dateLabel(date)}
              <X />
            </button>
          )}
          {skill && (
            <button className="chip" onClick={() => change({ skill: "" })}>
              {skill.name}
              <X />
            </button>
          )}
        </div>
        {filtered.length ? (
          filtered
            .slice(0, limit)
            .map((j) => <JobRow key={j.id} job={j} full />)
        ) : (
          <EmptyJobs />
        )}
        {filtered.length > limit && (
          <button
            className="btn more"
            onClick={() => update({ limit: limit + pageSize })}
          >
            Show more jobs
          </button>
        )}
      </section>
    </Page>
  );
}
