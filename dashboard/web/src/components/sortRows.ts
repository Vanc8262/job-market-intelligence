/** Ordering of a sortable table. A missing value sorts last in both directions. */
export type SortValue = string | number | null;

export interface Sort {
  key: string;
  descending: boolean;
}

/** A click on the sorted column turns it round; a new column starts A–Z or largest first. */
export function nextSort(sort: Sort, key: string, textFirst: boolean): Sort {
  if (sort.key === key) return { key, descending: !sort.descending };
  return { key, descending: !textFirst };
}

/** A sorted copy; ties keep the given order. */
export function sortRows<T>(rows: T[], value: (row: T) => SortValue, descending: boolean): T[] {
  return [...rows].sort((a, b) => {
    const left = value(a);
    const right = value(b);
    if (left === null || right === null) return Number(left === null) - Number(right === null);
    const order =
      typeof left === "string" || typeof right === "string"
        ? String(left).localeCompare(String(right), "en", { sensitivity: "base" })
        : left - right;
    return descending ? -order : order;
  });
}
