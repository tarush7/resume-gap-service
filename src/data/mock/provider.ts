import { z } from "zod";
import { decisions, workspaceSchema, type Reviews } from "../../domain/model";
import type { WorkspaceProvider } from "../provider";
import workspaceUrl from "./workspace.json?url";

const storageKey = "ascend-wireframe-v2";
const reviewSchema = z.record(z.string(), z.enum(decisions));

// The prototype wrote an empty string for an undone decision.
function readReviews(fallback: Reviews): Reviews {
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return fallback;
    const stored = z
      .record(z.string(), z.enum([...decisions, ""]))
      .parse(JSON.parse(raw));
    return reviewSchema.parse(
      Object.fromEntries(Object.entries(stored).filter(([, status]) => status)),
    );
  } catch {
    return fallback;
  }
}

export function createSampleProvider(): WorkspaceProvider {
  let initial: Reviews = {};
  let reviews: Reviews = {};
  return {
    async load(signal) {
      const response = await fetch(workspaceUrl, { signal });
      if (!response.ok) throw new Error("Could not load sample workspace");
      const json: unknown = await response.json();
      const data = workspaceSchema.parse(json);
      signal.throwIfAborted();
      initial = z.object({ reviews: reviewSchema }).parse(json).reviews;
      reviews = readReviews(initial);
      return { data, reviews };
    },
    async setReview(id, decision) {
      reviews = { ...reviews };
      if (decision) reviews[id] = decision;
      else delete reviews[id];
      try {
        localStorage.setItem(storageKey, JSON.stringify(reviews));
      } catch {
        // Storage is optional. Keep decisions available for the current session.
      }
      return reviews;
    },
    async resetSample() {
      reviews = initial;
      try {
        localStorage.removeItem(storageKey);
      } catch {
        // Private browsing can disable storage.
      }
      return reviews;
    },
  };
}
