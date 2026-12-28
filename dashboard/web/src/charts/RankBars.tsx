import { count, share } from "../format";
import type { Cell } from "../components/ShowValues";
import { NoRows, percent } from "./chartParts";
import "./RankBars.css";

export interface RankRow {
  label: string;
  postings: number;
  share: number;
}

export function rankValues(rows: RankRow[], caption = "Ranked shares", name = "Name") {
  return {
    caption,
    columns: [name, "Share", "Postings"],
    rows: rows.map((row): Cell[] => [row.label, share(row.share), row.postings]),
  };
}

/**
 * A ranked list in the order given, each with a thin bar scaled to the largest share. The row
 * named by `highlight` is amber and hatched ("Not classified").
 */
export function RankBars({
  rows,
  highlight,
  label = "Ranked shares of market postings",
}: {
  rows: RankRow[];
  highlight?: string;
  label?: string;
}) {
  if (rows.length === 0) return <NoRows />;
  const largest = Math.max(...rows.map((row) => row.share)) || 1;
  return (
    <div className="chart">
      <ol className="chart-rows" aria-label={label}>
        {rows.map((row) => (
          <li
            key={row.label}
            className={row.label === highlight ? "rank-row rank-row--marked" : "rank-row"}
          >
            <span className="rank-label">
              <span>{row.label}</span>
              <span className="rank-track" aria-hidden="true">
                <span className="rank-bar" style={{ width: percent(row.share, largest) }} />
              </span>
            </span>
            <span className="chart-figures">
              <span className="chart-value">{share(row.share)}</span>
              <span className="chart-interval">
                {count(row.postings)}
                <span className="visually-hidden">
                  {row.postings === 1 ? " posting" : " postings"}
                </span>
              </span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
