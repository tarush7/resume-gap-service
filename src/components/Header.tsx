import { useState } from "react";
import { Link, NavLink } from "react-router-dom";
import {
  LayoutGrid,
  BriefcaseBusiness,
  ChartNoAxesCombined,
  ScanText,
  Database,
  RotateCcw,
} from "lucide-react";
import { routes, type Path } from "../app/navigation";
import { useWorkspace } from "../app/workspace";
import { Modal } from "./Controls";

const icons = {
  "/": LayoutGrid,
  "/jobs": BriefcaseBusiness,
  "/skill-demand": ChartNoAxesCombined,
  "/resume-gaps": ScanText,
};

export function Header() {
  const { href, sample, resetSample } = useWorkspace();
  const [showInfo, setShowInfo] = useState(false);
  return (
    <>
      <header>
        <div className="wrap bar">
          <Link className="brand" to={href("/")}>
            <svg
              width="35"
              height="35"
              viewBox="0 0 36 36"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M1 31 16 4Q18 1 20 4L35 31H26L18 16 10 31Z"
                fill="#6651ee"
              />
              <path d="M14 31 19 22 24 31Z" fill="#ab9efa" />
            </svg>
            Ascend
          </Link>
          <nav aria-label="Main">
            {(Object.keys(routes) as Path[]).map((path) => {
              const Icon = icons[path];
              return (
                <NavLink
                  key={path}
                  to={href(path)}
                  end
                  className={({ isActive }) => (isActive ? "selected" : "")}
                >
                  <Icon />
                  {routes[path]}
                </NavLink>
              );
            })}
          </nav>
          <div className="profile">
            {sample && (
              <button onClick={() => setShowInfo(true)} className="sample">
                <Database />
                Sample data
              </button>
            )}
            <span className="avatar">TK</span>
          </div>
        </div>
      </header>
      {showInfo && (
        <Modal label="Sample data" close={() => setShowInfo(false)}>
          <h2>Sample workspace</h2>
          <p>
            Explore fictional AI engineering roles for the period ending 18
            December 2026. All scores, postings and resume examples are
            illustrative.
          </p>
          <h3>Try a chart</h3>
          <p>
            Select a daily bar or anywhere within a date column to open jobs.
            Select a ring segment to inspect resume evidence. Skill counts
            include each source job once per skill.
          </p>
          <h3>Review a match</h3>
          <p>
            Scores of 80 and above are strong fits in this demo. Job scores use
            the AI engineering resume. Switching versions changes the coverage
            analysis. Shortlist and pass decisions stay in this browser when
            storage is available.
          </p>
          <button
            className="btn"
            onClick={() => {
              void resetSample();
              setShowInfo(false);
            }}
          >
            <RotateCcw />
            Reset sample workspace
          </button>
        </Modal>
      )}
    </>
  );
}
