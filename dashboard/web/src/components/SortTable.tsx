import { useId, useState, type ReactNode } from "react";
import { percent } from "../charts/chartParts";
import { count } from "../format";
import { nextSort, sortRows, type Sort, type SortValue } from "./sortRows";
import "./fields.css";
import "./SortTable.css";

export interface Column<T> {
  key: string;
  label: string;
  /** How the status line names the column when its label is not enough. */
  sortedAs?: string;
  value: (row: T) => SortValue;
  cell: (row: T) => ReactNode;
  /** A text column starts A–Z and is set in the text face. */
  text?: boolean;
}

/** A share under its bar, on one scale for every row. */
export function ShareBar({ share, largest }: { share: number; largest: number }) {
  return (
    <span className="table-track" aria-hidden="true">
      <span className="table-bar" style={{ width: percent(share, largest) }} />
    </span>
  );
}

/**
 * A table that can be searched by its first column and sorted by any, showing the first rows
 * until asked for all. The first column names each row.
 */
export function SortTable<T>({
  rows: given,
  columns,
  initial,
  noun,
  caption,
  regionLabel,
  shownAtFirst = 20,
}: {
  rows: T[];
  columns: Column<T>[];
  initial: Sort;
  /** The plural of what a row is: "skills". */
  noun: string;
  caption: string;
  regionLabel: string;
  shownAtFirst?: number;
}) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState(initial);
  const [all, setAll] = useState(false);
  const searchId = useId();
  const tableId = useId();

  const [name, ...rest] = columns as [Column<T>, ...Column<T>[]];
  const wanted = search.trim().toLowerCase();
  const matches = given.filter((row) =>
    String(name.value(row) ?? "")
      .toLowerCase()
      .includes(wanted),
  );
  const sorted = columns.find((column) => column.key === sort.key) ?? name;
  const rows = sortRows(matches, sorted.value, sort.descending);
  const shown = all ? rows : rows.slice(0, shownAtFirst);

  return (
    <>
      <div className="field-row">
        <label htmlFor={searchId}>Search these {noun}</label>
        <input
          id={searchId}
          type="search"
          value={search}
          aria-controls={tableId}
          onChange={(event) => setSearch(event.target.value)}
        />
        <p role="status" className="note">
          Showing {count(shown.length)} of {count(rows.length)} {wanted ? `matching ${noun}` : noun}
          , sorted by {sorted.sortedAs ?? sorted.label.toLowerCase()},{" "}
          {sort.descending ? "descending" : "ascending"}.
        </p>
      </div>
      <div className="table-scroll" role="region" aria-label={regionLabel} tabIndex={0}>
        <table className="values sort-table" id={tableId}>
          <caption className="visually-hidden">{caption}</caption>
          <thead>
            <tr>
              {columns.map((column) => {
                const active = sort.key === column.key;
                return (
                  <th
                    key={column.key}
                    scope="col"
                    className={column.text ? "sort-text" : undefined}
                    aria-sort={active ? (sort.descending ? "descending" : "ascending") : undefined}
                  >
                    <button
                      type="button"
                      onClick={() => setSort(nextSort(sort, column.key, column.text === true))}
                    >
                      {column.label}
                      <span aria-hidden="true">
                        {active ? (sort.descending ? " ▼" : " ▲") : ""}
                      </span>
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={String(name.value(row))}>
                <th scope="row">{name.cell(row)}</th>
                {rest.map((column) => (
                  <td key={column.key} className={column.text ? "sort-text" : undefined}>
                    {column.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && (
        <p>{wanted ? `No listed ${noun} match “${search.trim()}”.` : "No rows to show."}</p>
      )}
      {rows.length > shownAtFirst && (
        <div>
          <button
            type="button"
            className="btn"
            aria-controls={tableId}
            onClick={() => setAll(!all)}
          >
            {all ? `Show the first ${shownAtFirst}` : `Show all ${count(rows.length)}`}
          </button>
        </div>
      )}
    </>
  );
}
