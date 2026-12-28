/** The columns of the Top skills table that are plain values. */
import { categoryLabel } from "../../format";
import type { SkillShare } from "../../snapshot";

export function categoryText(row: SkillShare): string | null {
  return row.categories.length > 0 ? row.categories.map(categoryLabel).join(", ") : null;
}
