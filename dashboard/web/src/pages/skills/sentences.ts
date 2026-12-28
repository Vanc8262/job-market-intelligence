/**
 * The answers above each Skills block: plain wording of stored values. Picking the largest or
 * smallest stored share is the only comparison made.
 */
import { categoryLabel, familyLabel, skillLabel, wholePercent } from "../../format";
import type { CountShare, SkillByFamily, SkillShare } from "../../snapshot";

/** The three skills in the most postings. `top` arrives ordered by postings. */
export function topSkillsTitle(top: SkillShare[]): string {
  const names = top.slice(0, 3).map((row, i) => (i === 0 ? skillLabel(row.skill) : row.skill));
  if (names.length === 0) return "No skill was found in market postings";
  if (names.length === 1) return `${names[0]} is the only skill found in market postings`;
  const list = `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  return `${list} appear in the most market postings`;
}

/** One skill's lowest and highest family by posterior mean. */
export function oneSkillTitle(row: SkillByFamily, families: string[]): string {
  const cells = families.flatMap((family) => row.cells.filter((c) => c.family === family));
  const name = skillLabel(row.skill);
  if (cells.length < 2) return `${name} by role family`;
  const low = cells.reduce((a, b) => (b.interval.mean < a.interval.mean ? b : a));
  const high = cells.reduce((a, b) => (b.interval.mean > a.interval.mean ? b : a));
  const words = (family: string) =>
    familyLabel(family).replace(/^(?!IT\b)./, (c) => c.toLowerCase());
  return (
    `${name} ranges from ${wholePercent(low.interval.mean)} of ${words(low.family)} roles ` +
    `to ${wholePercent(high.interval.mean)} of ${words(high.family)} roles (posterior means)`
  );
}

export function categoriesTitle(categories: CountShare[]): string {
  if (categories.length === 0) return "No skill category is listed";
  const top = categories.reduce((a, b) => (b.postings > a.postings ? b : a));
  const tied = categories.filter((row) => row.postings === top.postings).length > 1;
  const rank = tied ? "among the most common categories" : "the most common category";
  return `${categoryLabel(top.label)} is ${rank}, in ${wholePercent(top.share)} of market postings`;
}
