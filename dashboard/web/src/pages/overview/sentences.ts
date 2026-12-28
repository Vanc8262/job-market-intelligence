/**
 * The answers above each Overview block: plain wording of stored values. Picking the largest or
 * smallest stored share is the only comparison made.
 */
import { familyLabel, share, wholePercent } from "../../format";
import type { CountShare, SkillByFamily } from "../../snapshot";

/** A family inside a sentence: "data science", "IT support". */
function familyWords(family: string): string {
  return family.replaceAll("_", " ").replace(/^it\b/, "IT");
}

/** Capitalizes a plain lower-case word; "iOS", "dbt" and "SQL" keep their own spelling. */
function startOfSentence(text: string): string {
  return /^[a-z]{4,}\b/.test(text) ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

/** "a", "a and b", "a, b and c". */
function list(items: string[]): string {
  if (items.length < 2) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/**
 * The skill whose share differs most between families. Ties go to the skill listed first (the
 * most asked for), and to the family shown first.
 */
export function skillSpreadTitle(skills: SkillByFamily[], families: string[]): string {
  const rows = skills.flatMap((row) => {
    const cells = families.flatMap((family) => row.cells.filter((c) => c.family === family));
    if (cells.length === 0) return [];
    const low = cells.reduce((a, b) => (b.interval.mean < a.interval.mean ? b : a));
    const high = cells.reduce((a, b) => (b.interval.mean > a.interval.mean ? b : a));
    const spread = high.interval.mean - low.interval.mean;
    return [{ skill: startOfSentence(row.skill), cells: cells.length, low, high, spread }];
  });
  if (rows.length === 0) return "Skill shares by role family";
  const { skill, cells, low, high } = rows.reduce((a, b) => (b.spread > a.spread ? b : a));
  const lowShare = wholePercent(low.interval.mean);
  const highShare = wholePercent(high.interval.mean);
  if (cells === 1) return `${skill} is in ${highShare} of ${familyWords(high.family)} roles`;
  if (lowShare === highShare) return `${skill} is in ${highShare} of roles in each family shown`;
  return (
    `${skill} ranges from ${lowShare} of ${familyWords(low.family)} roles ` +
    `to ${highShare} of ${familyWords(high.family)} roles`
  );
}

/** The largest named family, or the families tied for it. "Not classified" is not one. */
export function largestFamilyTitle(families: CountShare[]): string {
  if (families.length === 0) return "No posting is in a named role family";
  const most = Math.max(...families.map((row) => row.postings));
  const top = families.filter((row) => row.postings === most);
  const percent = wholePercent(top[0]!.share);
  if (top.length === 1) {
    return `${familyLabel(top[0]!.label)} is the largest family, at ${percent} of market postings`;
  }
  if (top.length === 2) {
    const names = `${familyLabel(top[0]!.label)} and ${familyWords(top[1]!.label)}`;
    return `${names} lead, at ${percent} of market postings each`;
  }
  return `${top.length} families lead, at ${percent} of market postings each`;
}

/** The most common stated workplace type, then how many postings state pay. */
export function wherePayTitle(workplace: CountShare[], payShare: number | null): string {
  const pay = `${wholePercent(payShare)} of postings state pay`;
  const stated = workplace.filter((row) => row.label.toLowerCase() !== "unknown");
  if (stated.length === 0) return `No workplace type is stated; ${pay}`;
  const most = Math.max(...stated.map((row) => row.postings));
  const top = stated.filter((row) => row.postings === most);
  const names = startOfSentence(list(top.map((row) => row.label.toLowerCase())));
  const percent = wholePercent(top[0]!.share);
  const places =
    top.length === 1
      ? `${names} is the most common workplace, at ${percent}`
      : `${names} are the most common workplaces, at ${percent} each`;
  return `${places}; ${pay}`;
}

/** "87.6%": the complement of the stored share that states pay. */
export function statesNoPay(payShare: number): string {
  return share(1 - payShare);
}
