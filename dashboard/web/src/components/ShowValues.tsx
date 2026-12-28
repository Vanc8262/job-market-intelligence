import { count, DASH } from "../format";
import { Disclosure } from "./Disclosure";

/** A cell: already formatted text, a count, or nothing. Format shares and money first. */
export type Cell = string | number | null;

function text(cell: Cell): string {
  if (cell === null) return DASH;
  return typeof cell === "number" ? count(cell) : cell;
}

/** "Show values": the exact table behind a chart. The first column names each row. */
export function ShowValues({
  caption,
  columns,
  rows,
}: {
  caption: string;
  columns: string[];
  rows: Cell[][];
}) {
  return (
    <Disclosure
      label={
        <>
          Show values<span className="visually-hidden">: {caption}</span>
        </>
      }
      openLabel={
        <>
          Hide values<span className="visually-hidden">: {caption}</span>
        </>
      }
    >
      <div className="table-scroll" role="region" aria-label={caption} tabIndex={0}>
        <table className="values">
          <caption>{caption}</caption>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column} scope="col">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {row.map((cell, position) =>
                  position === 0 ? (
                    <th key={position} scope="row">
                      {text(cell)}
                    </th>
                  ) : (
                    <td key={position}>{text(cell)}</td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Disclosure>
  );
}
