import { useLocation, useNavigate } from "react-router-dom";
import { useMemo } from "react";
import type { Workspace, Level } from "../domain/model";
import {
  defaultQueue,
  filterOptions,
  queryString,
  readQuery,
  type Query,
} from "../domain/filters";

export const routes = {
  "/": "Overview",
  "/jobs": "Jobs",
  "/skill-demand": "Skill demand",
  "/resume-gaps": "Resume gaps",
} as const;
export type Path = keyof typeof routes;

export function useNavigation(data: Workspace) {
  const { pathname, search, state } = useLocation();
  const navigate = useNavigate();
  const options = useMemo(() => filterOptions(data), [data]);
  const query = useMemo(
    () => readQuery(new URLSearchParams(search), data, options),
    [search, data, options],
  );

  function href(path: string, changes: Partial<Query> = {}) {
    return path + queryString({ ...query, job: "", ...changes });
  }
  function update(changes: Partial<Query>) {
    navigate(href(pathname, changes), { replace: true });
  }
  function openJob(id: string) {
    navigate(href(pathname, { job: id }), { state: { fromList: true } });
  }
  function closeJob() {
    if (state?.fromList) navigate(-1);
    else update({ job: "" });
  }
  function jobs({
    date = "",
    metric = 0,
    skill = "",
  }: { date?: string; metric?: number; skill?: string } = {}) {
    navigate(
      href("/jobs", {
        ...defaultQueue,
        date,
        skill,
        ...(metric === 1 && { fit: "Strong fit" }),
        ...(metric === 2 && { view: "Shortlisted" }),
      }),
    );
  }
  function gaps(level: Level | "All evidence" = "All evidence", focus = "") {
    navigate(href("/resume-gaps", { level, focus }));
  }
  function chooseSkill(id: string, destination?: Path) {
    if (destination === "/resume-gaps") gaps("All evidence", id);
    else if (destination) navigate(href(destination, { focus: id }));
    else update({ focus: id });
    if (window.matchMedia("(max-width:925px)").matches) {
      requestAnimationFrame(() =>
        document
          .querySelector(".detail")
          ?.scrollIntoView({ behavior: "smooth" }),
      );
    }
  }
  return {
    query,
    options,
    href,
    update,
    openJob,
    closeJob,
    jobs,
    gaps,
    chooseSkill,
  };
}
