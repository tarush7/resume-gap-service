import { useEffect, useState, type ReactNode } from "react";
import { SlidersHorizontal, CalendarDays, X, Search } from "lucide-react";
import { useWorkspace } from "../app/workspace";
import { routes, type Path } from "../app/navigation";
import {
  allFilters,
  defaultFilters,
  filterKeys,
  periods,
  pageSize,
  type Filters,
} from "../domain/filters";
import { Drop, Modal } from "./Controls";

export function EmptyJobs() {
  const { update } = useWorkspace();
  return (
    <div className="empty">
      <Search />
      <h3>No matching jobs</h3>
      <button className="btn" onClick={() => update(defaultFilters)}>
        Reset filters
      </button>
    </div>
  );
}

export function Page({
  path,
  subtitle,
  children,
}: {
  path: Path;
  subtitle: string;
  children: ReactNode;
}) {
  const { query, update, current } = useWorkspace();
  const [editing, setEditing] = useState(false);
  const active = filterKeys.filter((key) => query[key] !== allFilters[key]);
  const periodLabels = periods.map((d) => "Last " + d + " days");
  useEffect(() => {
    document.title = routes[path] + " · Ascend";
  }, [path]);
  return (
    <>
      <div className="title">
        <div>
          <h1>{routes[path]}</h1>
          <p>{subtitle}</p>
        </div>
        <div className="controls">
          <button className="btn" onClick={() => setEditing(true)}>
            <SlidersHorizontal />
            Filters{active.length ? " (" + active.length + ")" : ""}
          </button>
          <Drop
            label="Discovery period"
            icon={CalendarDays}
            items={periodLabels}
            value={"Last " + query.days + " days"}
            set={(label) =>
              update({
                days: periods[periodLabels.indexOf(label)],
                date: "",
                limit: pageSize,
              })
            }
          />
        </div>
      </div>
      {active.length > 0 && (
        <div className="chips">
          {active.map((key) => (
            <button
              className="chip"
              key={key}
              onClick={() =>
                update({ [key]: allFilters[key], limit: pageSize })
              }
            >
              {query[key]}
              <X />
            </button>
          ))}
        </div>
      )}
      {current.length ? children : <EmptyJobs />}
      {editing && <FilterDialog close={() => setEditing(false)} />}
    </>
  );
}

function FilterDialog({ close }: { close: () => void }) {
  const { options, query, update } = useWorkspace();
  const [draft, set] = useState<Filters>({
    city: query.city,
    source: query.source,
    role: query.role,
  });
  return (
    <Modal label="Filter jobs" close={close}>
      <h2>Filter jobs</h2>
      <p>These filters apply across all four views.</p>
      {(["role", "city", "source"] as const).map((key, i) => (
        <div className="field" key={key}>
          <strong>{["Role", "Location", "Source"][i]}</strong>
          <Drop
            label={key}
            items={options[key]}
            value={draft[key]}
            set={(value) => set({ ...draft, [key]: value })}
          />
        </div>
      ))}
      <div className="actions">
        <button className="btn" onClick={() => set(allFilters)}>
          Clear filters
        </button>
        <button
          className="btn primary"
          onClick={() => {
            update({ ...draft, limit: pageSize });
            close();
          }}
        >
          Apply filters
        </button>
      </div>
    </Modal>
  );
}
