import { count, intervalFigures, interval, share, wholePercent } from "../format";
import type { Cell } from "../components/ShowValues";
import { Axis, Grid, niceAxis, NoRows, percent } from "./chartParts";

export interface IntervalRow {
  label: string;
  share: number | null;
  low?: number | null;
  high?: number | null;
  n?: number | null;
}

const bounds = (row: IntervalRow) =>
  typeof row.low === "number" && typeof row.high === "number"
    ? { low: row.low, high: row.high }
    : null;

export function intervalValues(
  rows: IntervalRow[],
  caption = "Shares and intervals",
  level = 0.9,
) {
  return {
    caption,
    columns: ["Name", "Share", `${wholePercent(level)} interval`, "n"],
    rows: rows.map((row): Cell[] => {
      const range = bounds(row);
      return [row.label, share(row.share), range && interval(range), row.n ?? null];
    }),
  };
}

/** Horizontal bars from zero on one shared axis, each with its credible interval. */
export function IntervalBars({
  rows,
  max,
  label = "Shares with their intervals",
  level = 0.9,
}: {
  rows: IntervalRow[];
  max?: number;
  label?: string;
  level?: number;
}) {
  if (rows.length === 0) return <NoRows />;
  const ticks = niceAxis(
    Math.max(max ?? 0, ...rows.map((row) => Math.max(row.share ?? 0, row.high ?? 0))),
  );
  const top = ticks[ticks.length - 1]!;
  return (
    <div className="chart">
      <ul className="chart-rows" aria-label={label}>
        {rows.map((row, index) => {
          const range = bounds(row);
          return (
            <li key={index} className="chart-row">
              <span className="chart-label">
                <span className="chart-name">{row.label}</span>
                {row.n != null && <span className="chart-n">n {count(row.n)}</span>}
              </span>
              <span className="chart-track" aria-hidden="true">
                <Grid ticks={ticks} />
                {row.share !== null && (
                  <span className="chart-bar" style={{ width: percent(row.share, top) }} />
                )}
                {range && (
                  <span
                    className="chart-whisker"
                    style={{
                      left: percent(range.low, top),
                      width: percent(range.high - range.low, top),
                    }}
                  />
                )}
              </span>
              <span className="chart-figures">
                <span className="chart-value">{share(row.share)}</span>
                {range && (
                  <span className="chart-interval">
                    <span className="visually-hidden">interval </span>
                    {intervalFigures(range)}
                  </span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      <Axis ticks={ticks} />
      {rows.some(bounds) && (
        <p className="chart-key">
          Bracket and small figures: {wholePercent(level)} credible interval.
        </p>
      )}
    </div>
  );
}
