/** The answers above each Roles block: plain wording of stored values. */
import { count, familyLabel, wholePercent, share } from "../../format";
import type { CountShare, TitleRow } from "../../snapshot";

export const NO_LEVEL = "No level found";

export function levelLabel(level: string): string {
  if (level === "unknown") return NO_LEVEL;
  return level.charAt(0).toUpperCase() + level.slice(1);
}

export function unclassifiedTitle(row: CountShare): string {
  if (row.postings === 0) return "No market posting is left unclassified";
  return `${share(row.share)} of market postings are not classified into a role family`;
}

export function unclassifiedNote(row: CountShare): string {
  const word = row.postings === 1 ? "posting has" : "postings have";
  return (
    `${familyLabel(row.label)}: ${count(row.postings)} ${word} a title that matches no ` +
    "family rule yet."
  );
}

/** The most common level that was found. "unknown" is the absence of one, never a level. */
export function seniorityTitle(rows: CountShare[]): string {
  const levels = rows.filter((row) => row.label !== "unknown");
  if (levels.length === 0) return "No seniority level was found in a job title";
  const most = Math.max(...levels.map((row) => row.postings));
  const top = levels.filter((row) => row.postings === most);
  const rank = top.length === 1 ? "the most common level" : "among the most common levels";
  return (
    `${levelLabel(top[0]!.label)} is ${rank} found in job titles, ` +
    `on ${wholePercent(top[0]!.share)} of market postings`
  );
}

export function titlesTitle(titles: TitleRow[]): string {
  const first = titles[0];
  if (!first) return "No job title is listed";
  const tied = titles[1]?.postings === first.postings;
  return (
    `${first.title} is ${tied ? "among the most common titles" : "the most common title"}, ` +
    `on ${share(first.share)} of market postings`
  );
}
