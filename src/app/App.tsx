import { useEffect, useLayoutEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import type { WorkspaceProvider, WorkspaceSnapshot } from "../data/provider";
import { Header } from "../components/Header";
import { JobDrawer } from "../components/JobDrawer";
import { Overview } from "../pages/Overview";
import { Jobs } from "../pages/Jobs";
import { SkillDemand } from "../pages/SkillDemand";
import { ResumeGaps } from "../pages/ResumeGaps";
import { useWorkspace, WorkspaceContext } from "./workspace";

type LoadState =
  | { status: "loading" | "error" }
  | { status: "ready"; snapshot: WorkspaceSnapshot };

export function App({ provider }: { provider: WorkspaceProvider }) {
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [attempt, retry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setState({ status: "loading" });
    provider.load(signal).then(
      (snapshot) => {
        if (!signal.aborted) setState({ status: "ready", snapshot });
      },
      () => {
        if (!signal.aborted) setState({ status: "error" });
      },
    );
    return () => controller.abort();
  }, [provider, attempt]);

  if (state.status !== "ready")
    return (
      <main className="wrap empty">
        <h1>Ascend</h1>
        {state.status === "loading" ? (
          <p role="status">Loading workspace…</p>
        ) : (
          <>
            <p role="alert">Couldn’t load your workspace. Please try again.</p>
            <button className="btn primary" onClick={() => retry((n) => n + 1)}>
              Retry
            </button>
          </>
        )}
      </main>
    );

  return (
    <WorkspaceContext provider={provider} snapshot={state.snapshot}>
      <Layout />
    </WorkspaceContext>
  );
}

function Layout() {
  const { pathname } = useLocation();
  const { data, query, writeError } = useWorkspace();
  const job = data.jobs.find((j) => j.id === query.job);
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return (
    <>
      <Header />
      <main className="wrap">
        {writeError && !job && (
          <p role="alert">Couldn’t save your review. Please try again.</p>
        )}
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/skill-demand" element={<SkillDemand />} />
          <Route path="/resume-gaps" element={<ResumeGaps />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      {job && <JobDrawer key={job.id} job={job} />}
    </>
  );
}
