import {
  Orbit,
  Layers,
  Triangle,
  Hexagon,
  AudioLines,
  Box,
  Bookmark,
} from "lucide-react";
import { dateLabel } from "../domain/dates";
import type { Job } from "../domain/model";
import { useWorkspace } from "../app/workspace";
import { IconButton } from "./Controls";

const logos = [Orbit, Layers, Triangle, Hexagon, AudioLines, Box];
export function Mark({ job }: { job: Job }) {
  const Icon = logos[job.logo];
  return (
    <span className={"mark mark" + job.logo}>
      <Icon size={23} strokeWidth={2.25} />
    </span>
  );
}

export function JobIdentity({ job }: { job: Job }) {
  return (
    <>
      <Mark job={job} />
      <div className="identity">
        <strong>{job.title}</strong>
        <span>
          {job.company} · {job.city}
        </span>
      </div>
    </>
  );
}

export function JobRow({ job, full = false }: { job: Job; full?: boolean }) {
  const { reviews, save, openJob, saving } = useWorkspace();
  const status = reviews[job.id];
  const saved = status === "Shortlisted";
  return (
    <div className={"job " + (full ? "full" : "")}>
      <button className="row" onClick={() => openJob(job.id)}>
        <JobIdentity job={job} />
        {full && (
          <div className="origin">
            {job.source}
            <span>{dateLabel(job.discoveredOn)}</span>
          </div>
        )}
        {full && <div className="review">{status || "To review"}</div>}
        <div className="fit">
          {job.score === null ? (
            <span>Pending</span>
          ) : (
            <>
              <b
                className={
                  "score " +
                  (job.tier === "Low fit"
                    ? "low"
                    : job.tier === "Possible fit"
                      ? "mid"
                      : "")
                }
              >
                {job.score}%
              </b>
              <span>{job.tier}</span>
            </>
          )}
        </div>
      </button>
      <IconButton
        disabled={saving}
        title={saved ? "Remove from shortlist" : "Shortlist " + job.title}
        onClick={() => save(job.id, saved ? null : "Shortlisted")}
        active={saved}
      >
        <Bookmark fill={saved ? "currentColor" : "none"} />
      </IconButton>
    </div>
  );
}
