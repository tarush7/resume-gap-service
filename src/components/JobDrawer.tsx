import { useState } from "react";
import { Bookmark, FileText } from "lucide-react";
import { useWorkspace } from "../app/workspace";
import { dateLabel } from "../domain/dates";
import type { Job } from "../domain/model";
import { Badge } from "./Badge";
import { Modal } from "./Controls";
import { Mark } from "./JobRow";

export function JobDrawer({ job }: { job: Job }) {
  const {
    data,
    reviews,
    save,
    saving,
    closeJob,
    writeError,
    evaluationResume,
    sample,
  } = useWorkspace();
  const status = reviews[job.id];
  const skills = data.skills.filter((s) => job.skillIds.includes(s.id));
  const [post, setPost] = useState(false);
  return (
    <Modal wide label={job.title + " at " + job.company} close={closeJob}>
      <Mark job={job} />
      <h2>{job.title}</h2>
      <p>
        {job.company} · {job.city} · {job.source} ·{" "}
        {dateLabel(job.discoveredOn)}
      </p>
      <div className="callout">
        <div className="spread">
          <h3>
            {job.score === null ? "Score pending" : job.score + "% match"}
          </h3>
          {job.tier !== "Pending" && <b>{job.tier}</b>}
        </div>
        <p>{job.focus}</p>
        <small>
          {sample ? "Sample evaluation" : "Evaluation"} against the{" "}
          {evaluationResume.name} resume
        </small>
      </div>
      <h3>Requirements and evidence</h3>
      {skills.map((s) => (
        <div className="req" key={s.id}>
          <div className="spread">
            <strong>{s.name}</strong>
            <Badge level={s.evidence[evaluationResume.id].level} />
          </div>
          <p>
            {s.evidence[evaluationResume.id].level === "No evidence"
              ? s.need
              : s.evidence[evaluationResume.id].proof}
          </p>
        </div>
      ))}
      {sample && (
        <button
          className="link"
          aria-expanded={post}
          onClick={() => setPost(!post)}
        >
          <FileText />
          {post ? "Hide" : "View"} sample posting
        </button>
      )}
      {post && (
        <section>
          <h3>
            {job.title} at {job.company}
          </h3>
          <p>
            {job.focus} Work with product and engineering to test, ship and
            maintain the service.
          </p>
          <ul>
            {skills.map((s) => (
              <li key={s.id}>{s.need}</li>
            ))}
          </ul>
        </section>
      )}
      {writeError && (
        <p role="alert">Couldn’t save your review. Please try again.</p>
      )}
      <div className="actions sticky">
        <button
          disabled={saving}
          className="btn"
          onClick={() => save(job.id, status === "Passed" ? null : "Passed")}
        >
          {status === "Passed" ? "Undo pass" : "Pass"}
        </button>
        <button
          disabled={saving}
          className="btn primary"
          onClick={() =>
            save(job.id, status === "Shortlisted" ? null : "Shortlisted")
          }
        >
          <Bookmark />
          {status === "Shortlisted" ? "Remove from shortlist" : "Shortlist"}
        </button>
      </div>
    </Modal>
  );
}
