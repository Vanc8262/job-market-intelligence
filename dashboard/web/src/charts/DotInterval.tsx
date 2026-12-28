import { count, interval, intervalFigures, share, wholePercent } from "../format";
import type { Cell } from "../components/ShowValues";
import { Axis, Grid, NoRows, percent } from "./chartParts";

export interface DotRow {
  label: string;
  n: number;
  mean: number;
  low: number;
  high: number;
  /** Postings in this row that name the thing counted, when the page has it. */
  naming?: number;
}

const TICKS = [0, 0.25, 0.5, 0.75, 1];

const byMean = (rows: DotRow[]) => [...rows].sort((a, b) => b.mean - a.mean);

export function dotValues(
  rows: DotRow[],
  caption = "Share by role family",
  name = "Role family",
  level = 0.9,
) {
  const counted = rows.length > 0 && rows.every((row) => row.naming !== undefined);
  return {
    caption,
    columns: [
      name,
      "Posterior mean share",
      `${wholePercent(level)} interval`,
      ...(counted ? ["Postings naming the skill"] : []),
      "n",
    ],
    rows: byMean(rows).map((row): Cell[] => [
      row.label,
      share(row.mean),
      interval(row),
      ...(counted ? [row.naming!] : []),
      row.n,
    ]),
  };
}

/** One row per family: a dot at the posterior mean above a bracket spanning its interval, 0 to 100%. */
export function DotInterval({
  rows,
  label = "Share by role family, highest first",
  level = 0.9,
}: {
  rows: DotRow[];
  label?: string;
  level?: number;
}) {
  if (rows.length === 0) return <NoRows />;
  return (
    <div className="chart">
      <ul className="chart-rows" aria-label={label}>
        {byMean(rows).map((row) => (
          <li key={row.label} className="chart-row">
            <span className="chart-label">
              <span className="chart-name">{row.label}</span>
              <span className="chart-n">n {count(row.n)}</span>
            </span>
            <span className="chart-track" aria-hidden="true">
              <Grid ticks={TICKS} />
              <span
                className="chart-whisker"
                style={{ left: percent(row.low, 1), width: percent(row.high - row.low, 1) }}
              />
              <span className="chart-dot" style={{ left: percent(row.mean, 1) }} />
            </span>
            <span className="chart-figures">
              <span className="chart-value">{share(row.mean)}</span>
              <span className="chart-interval">
                <span className="visually-hidden">interval </span>
                {intervalFigures(row)}
              </span>
            </span>
          </li>
        ))}
      </ul>
      <Axis ticks={TICKS} />
      <p className="chart-key">
        Dot: posterior mean. Bracket below it and small figures: {wholePercent(level)} credible
        interval.
      </p>
    </div>
  );
}
