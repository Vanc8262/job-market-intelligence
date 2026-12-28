import { ageHours } from "./format";
import type { Snapshot } from "./snapshot";

export type Light = "green" | "amber" | "red" | "unknown";

export interface HeaderStatus {
  light: Light;
  text: string;
  reasons: string[];
}

const WORDS: Record<Light, string> = {
  green: "Healthy",
  amber: "Needs attention",
  red: "Failed",
  unknown: "Status unknown",
};

/** The sections the Home page reads besides the pipeline itself. */
const HOME_SECTIONS = ["overview", "skills", "roles", "locations_pay", "project"] as const;

/**
 * The header light (design section 3). The export decides the status; the page only adds what
 * it alone can know: the snapshot's age, and a Home section missing when there is no pipeline.
 */
export function headerStatus(snapshot: Snapshot, now: Date): HeaderStatus {
  let light: Light = "unknown";
  const reasons: string[] = [];

  if (snapshot.pipeline) {
    light = snapshot.pipeline.status;
    reasons.push(...snapshot.pipeline.reasons);
  } else {
    reasons.push("The pipeline section could not be built.");
    const missing = HOME_SECTIONS.filter((name) => snapshot[name] === null);
    if (missing.length > 0) {
      light = "red";
      reasons.push(`Home sections could not be built: ${missing.join(", ")}.`);
    }
  }

  const age = ageHours(snapshot.built_at, now);
  if (age === null || age > snapshot.stale_after_hours) {
    if (light === "green") light = "amber";
    reasons.push(
      age === null
        ? "The age of this snapshot is unknown."
        : `This snapshot is more than ${snapshot.stale_after_hours} hours old.`,
    );
  }

  return { light, text: WORDS[light], reasons };
}
