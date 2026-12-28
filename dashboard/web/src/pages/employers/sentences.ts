/** The answers above each Employers block: stored shares, at most added together. */
import { count, share } from "../../format";
import type { EmployerRow, Employers } from "../../snapshot";

const TOP = 10;

/** The rows the page may show: a watchlist label is never one of them. */
export function marketEmployers<T extends { employer: string }>(rows: T[]): T[] {
  return rows.filter((row) => !row.employer.startsWith("watchlist#"));
}

/** `rows` arrive ordered by postings, so the first ten are the ten largest. */
export function concentrationTitle(rows: EmployerRow[]): string {
  const first = rows[0];
  if (!first) return "No employer has market postings";
  if (rows.length >= TOP) {
    const together = rows.slice(0, TOP).reduce((sum, row) => sum + row.share, 0);
    return (
      `The ${TOP} employers with the most postings account for ` +
      `${share(together)} of market postings`
    );
  }
  const tied = rows.filter((row) => row.postings === first.postings).length;
  return tied > 1
    ? `${tied} employers tie for the most postings, with ${share(first.share)} of market postings each`
    : `${first.employer} has the most postings: ${share(first.share)} of market postings`;
}

export function tableTitle(data: Employers, listed: number): string {
  if (listed === 0) return "No employer is listed";
  if (data.distinct_employers <= listed) {
    return `All ${count(listed)} employers with market postings`;
  }
  return (
    `The ${count(listed)} employers with the most postings, ` +
    `of ${count(data.distinct_employers)}`
  );
}
