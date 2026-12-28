/** The answers above each Project block: plain wording of stored values. */
import { count } from "../../format";
import type { ProjectItem } from "../../snapshot";

export type ProjectStatus = ProjectItem["status"];

/** The groups in reading order. A finished item's date is its end; any other date is due. */
export const GROUPS: { status: ProjectStatus; label: string; words: [string, string] }[] = [
  { status: "done", label: "Done", words: ["is done", "are done"] },
  { status: "in_progress", label: "In progress", words: ["is in progress", "are in progress"] },
  { status: "waiting", label: "Waiting", words: ["is waiting", "are waiting"] },
  { status: "not_started", label: "Next", words: ["is not started", "are not started"] },
];

export function groupTitle(items: number, [one, many]: [string, string]): string {
  return `${count(items)} ${items === 1 ? `item ${one}` : `items ${many}`}`;
}

export function projectTitle(items: ProjectItem[]): string {
  if (items.length === 0) return "No project item is listed";
  const done = items.filter((item) => item.status === "done").length;
  const noun = items.length === 1 ? "listed item" : "listed items";
  return `${count(done)} of ${count(items.length)} ${noun} ${done === 1 ? "is" : "are"} done`;
}

export function labelsTitle(done: number | null, target: number | null): string {
  if (done === null) return "The label count is not in this snapshot";
  const noun = done === 1 ? "posting label" : "posting labels";
  if (target === null) return `${count(done)} ${noun} so far`;
  return `${count(done)} of ${count(target)} posting labels so far`;
}
