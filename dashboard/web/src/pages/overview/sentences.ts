/**
 * The answers above each Overview block: plain wording of stored values. Picking the largest or
 * smallest stored share is the only comparison made.
 */
import { familyLabel, share, skillLabel, wholePercent } from "../../format";
import type { CountShare, SkillByFamily } from "../../snapshot";

/** A family inside a sentence: "data science", "IT support". */
function familyWords(family: string): string {
  return family.replaceAll("_", " ").replace(/^it\b/, "IT");
}

/**
 * The skill whose share differs most between families. A skill named like the family where it
 * peaks ("machine learning" in machine learning roles) says nothing, so it is passed over. Ties
 * go to the skill listed first (the most asked for), and to the family shown first.
 */
export function skillSpreadTitle(skills: SkillByFamily[], families: string[]): string {
  const rows = skills.flatMap((row) => {
    const cells = families.flatMap((family) => row.cells.filter((c) => c.family === family));
    if (cells.length === 0) return [];
    const low = cells.reduce((a, b) => (b.interval.mean < a.interval.mean ? b : a));
    const high = cells.reduce((a, b) => (b.interval.mean > a.interval.mean ? b : a));
    const spread = high.interval.mean - low.interval.mean;
    const named = row.skill.toLowerCase() === familyWords(high.family).toLowerCase();
    if (named) return [];
    return [{ skill: skillLabel(row.skill), cells: cells.length, low, high, spread }];
  });
  if (rows.length === 0) return "Skill shares by role family";
  const { skill, cells, low, high } = rows.reduce((a, b) => (b.spread > a.spread ? b : a));
  const lowShare = wholePercent(low.interval.mean);
  const highShare = wholePercent(high.interval.mean);
  const among = "among the families shown";
  if (cells === 1) {
    return `${skill} is in ${highShare} of ${familyWords(high.family)} roles, ${among}`;
  }
  if (lowShare === highShare) return `${skill} is in ${highShare} of roles in each family shown`;
  return (
    `${skill} ranges from ${lowShare} of ${familyWords(low.family)} roles ` +
    `to ${highShare} of ${familyWords(high.family)} roles ${among}`
  );
}

/** The largest named family, or the families tied for it. "Not classified" is not one. */
export function largestFamilyTitle(families: CountShare[]): string {
  if (families.length === 0) return "No posting is in a named role family";
  const most = Math.max(...families.map((row) => row.postings));
  const top = families.filter((row) => row.postings === most);
  const percent = wholePercent(top[0]!.share);
  if (top.length === 1) {
    return `${familyLabel(top[0]!.label)} is the largest named family, at ${percent} of market postings`;
  }
  if (top.length === 2) {
    const names = `${familyLabel(top[0]!.label)} and ${familyWords(top[1]!.label)}`;
    return `${names} lead, at ${percent} of market postings each`;
  }
  return `${top.length} families lead, at ${percent} of market postings each`;
}

/**
 * The share marked remote or hybrid, then how many postings state pay. Onsite is left out of the
 * heading: it includes every posting that names no workplace.
 */
export function wherePayTitle(workplace: CountShare[], payShare: number | null): string {
  const pay = `${wholePercent(payShare)} state pay`;
  if (workplace.length === 0) return `No workplace type is listed; ${pay}`;
  const marked = workplace
    .filter((row) => ["remote", "hybrid"].includes(row.label.toLowerCase()))
    .reduce((sum, row) => sum + row.share, 0);
  return `${wholePercent(Math.min(1, marked))} of postings are marked remote or hybrid; ${pay}`;
}

/** "87.6%": the complement of the stored share that states pay. */
export function statesNoPay(payShare: number): string {
  return share(1 - payShare);
}
