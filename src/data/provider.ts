import type { Decision, Reviews, Workspace } from "../domain/model";

export interface WorkspaceSnapshot {
  data: Workspace;
  reviews: Reviews;
}

// A future authenticated adapter can map stored evaluations and authorized
// review mutations to this contract. Components never need a GraphQL client.
export interface WorkspaceProvider {
  load(signal: AbortSignal): Promise<WorkspaceSnapshot>;
  setReview(jobId: string, decision: Decision | null): Promise<Reviews>;
  resetSample?: () => Promise<Reviews>;
}
