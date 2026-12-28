import type { Snapshot } from "./snapshot.gen";

export type * from "./snapshot.gen";

export const SCHEMA_VERSION = "1";

/** The fields of a snapshot that hold one section each. */
export type SectionName =
  | "overview"
  | "skills"
  | "roles"
  | "employers"
  | "locations_pay"
  | "pipeline"
  | "project";

/** A failure whose message is written for the reader of the page. */
export class SnapshotError extends Error {}

/** Accept a parsed snapshot.json only when its version is the one this build reads. */
export function parseSnapshot(value: unknown): Snapshot {
  if (value === null || typeof value !== "object" || !("schema_version" in value)) {
    throw new SnapshotError("snapshot.json is not a market snapshot.");
  }
  if (value.schema_version !== SCHEMA_VERSION) {
    throw new SnapshotError(
      `This page reads snapshot version ${SCHEMA_VERSION}, but the data is version ` +
        `${JSON.stringify(value.schema_version)}. The site needs to be rebuilt and redeployed.`,
    );
  }
  return value as Snapshot;
}

export async function fetchSnapshot(signal?: AbortSignal): Promise<Snapshot> {
  const response = await fetch("./snapshot.json", { signal, cache: "no-store" });
  if (!response.ok) {
    throw new SnapshotError(`snapshot.json could not be loaded (HTTP ${response.status}).`);
  }
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new SnapshotError("snapshot.json is not valid JSON.");
  }
  return parseSnapshot(body);
}
