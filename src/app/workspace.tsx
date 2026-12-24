import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useNavigate } from "react-router-dom";
import type { WorkspaceProvider, WorkspaceSnapshot } from "../data/provider";
import { windowDates } from "../domain/dates";
import type { Decision } from "../domain/model";
import { filterJobs, highestFit, rankSkills } from "../domain/selectors";
import { useNavigation } from "./navigation";

interface Props {
  provider: WorkspaceProvider;
  snapshot: WorkspaceSnapshot;
}

function useWorkspaceValue({ provider, snapshot }: Props) {
  const { data } = snapshot;
  const nav = useNavigation(data);
  const navigate = useNavigate();
  const { city, source, role, days } = nav.query;
  const [reviews, setReviews] = useState(snapshot.reviews);
  const [saving, setSaving] = useState(false);
  const [writeError, setWriteError] = useState(false);
  const evaluationResume = data.resumes.find(
    (r) => r.id === data.evaluationResumeId,
  )!;
  const resume =
    data.resumes.find((r) => r.id === nav.query.resume) ?? evaluationResume;
  const current = useMemo(
    () =>
      filterJobs(
        data.jobs,
        { city, source, role },
        windowDates(data.asOf, days),
      ),
    [data, city, source, role, days],
  );
  const ordered = useMemo(() => highestFit(current), [current]);
  const rows = useMemo(
    () => rankSkills(current, data.skills, resume.id),
    [current, data.skills, resume.id],
  );

  async function save(id: string, decision: Decision | null) {
    setSaving(true);
    setWriteError(false);
    try {
      setReviews(await provider.setReview(id, decision));
    } catch {
      setWriteError(true);
    } finally {
      setSaving(false);
    }
  }

  async function resetSample() {
    if (!provider.resetSample) return;
    setReviews(await provider.resetSample());
    setWriteError(false);
    navigate("/", { replace: true });
    window.scrollTo(0, 0);
  }

  return {
    ...nav,
    data,
    current,
    ordered,
    rows,
    resume,
    evaluationResume,
    reviews,
    saving,
    writeError,
    save,
    sample: !!provider.resetSample,
    resetSample,
  };
}

const Context = createContext<ReturnType<typeof useWorkspaceValue> | null>(
  null,
);
export function WorkspaceContext({
  children,
  ...props
}: Props & { children: ReactNode }) {
  const value = useWorkspaceValue(props);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useWorkspace() {
  const context = useContext(Context);
  if (!context) throw new Error("Workspace provider missing");
  return context;
}
