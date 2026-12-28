/** Ordering of the Top skills table. A missing value sorts last in both directions. */
import { categoryLabel } from "../../format";
import type { SkillShare } from "../../snapshot";

export const COLUMNS = [
  { key: "skill", label: "Skill" },
  { key: "postings", label: "Postings" },
  { key: "share", label: "Share" },
  { key: "interval", label: "Interval" },
  { key: "explicit", label: "Explicit" },
  { key: "inferred", label: "Inferred" },
  { key: "categories", label: "Categories" },
] as const;

export type SortKey = (typeof COLUMNS)[number]["key"];
export interface Sort {
  key: SortKey;
  descending: boolean;
}

export function categoryText(row: SkillShare): string | null {
  return row.categories.length > 0 ? row.categories.map(categoryLabel).join(", ") : null;
}

function valueOf(row: SkillShare, key: SortKey): string | number | null {
  if (key === "interval") return row.interval?.low ?? null;
  if (key === "categories") return categoryText(row);
  return row[key];
}

/** A click on the sorted column turns it round; a new column starts A–Z or largest first. */
export function nextSort(sort: Sort, key: SortKey): Sort {
  if (sort.key === key) return { key, descending: !sort.descending };
  return { key, descending: key !== "skill" && key !== "categories" };
}

/** A sorted copy; ties keep the snapshot's order. */
export function sortSkills(rows: SkillShare[], { key, descending }: Sort): SkillShare[] {
  return [...rows].sort((a, b) => {
    const left = valueOf(a, key);
    const right = valueOf(b, key);
    if (left === null || right === null) return Number(left === null) - Number(right === null);
    const order =
      typeof left === "string" || typeof right === "string"
        ? String(left).localeCompare(String(right), "en", { sensitivity: "base" })
        : left - right;
    return descending ? -order : order;
  });
}
