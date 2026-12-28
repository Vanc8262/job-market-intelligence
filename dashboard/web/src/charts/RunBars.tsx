import { count, dateTime, DASH, duration, minutesBetween, shortDate } from "../format";
import type { Cell } from "../components/ShowValues";
import type { RunSummary } from "../snapshot";
import { NoRows, percent } from "./chartParts";
import "./RunBars.css";

const OUTCOMES: Record<RunSummary["conclusion"], string> = {
  success: "Passed",
  failure: "Failed",
  cancelled: "Cancelled",
  skipped: "Skipped",
  unknown: "Unknown",
};

const newestFirst = (runs: RunSummary[]) =>
  [...runs].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));

/** Rows for "Show values"; offer the button only when there is a run history. */
export function runValues(runs: RunSummary[] | null, caption = "Run history") {
  return {
    caption,
    columns: ["Run", "Started", "Finished", "Duration", "Outcome"],
    rows: newestFirst(runs ?? []).map((run): Cell[] => [
      run.run_id,
      dateTime(run.started_at),
      dateTime(run.finished_at),
      duration(run.started_at, run.finished_at),
      OUTCOMES[run.conclusion],
    ]),
  };
}

/** One bar per run, newest first: height is duration; colour and a word give the outcome. */
export function RunBars({
  runs,
  label = "Duration and outcome of each run, newest first",
}: {
  runs: RunSummary[] | null;
  label?: string;
}) {
  if (runs === null) return <NoRows text="Run history is not collected yet." />;
  if (runs.length === 0) return <NoRows text="No runs to show." />;
  const longest = Math.max(
    0,
    ...runs.map((run) => minutesBetween(run.started_at, run.finished_at) ?? 0),
  );
  return (
    <div className="chart">
      <div className="table-scroll" role="region" aria-label={label} tabIndex={0}>
        <ol className="runs" aria-label={label}>
          {newestFirst(runs).map((run) => {
            const minutes = minutesBetween(run.started_at, run.finished_at);
            const text = duration(run.started_at, run.finished_at);
            return (
              <li key={run.run_id} className={`run run--${run.conclusion}`}>
                <span className="run-duration">{text}</span>
                <span className="run-track" aria-hidden="true">
                  {minutes !== null && (
                    <span
                      className="run-bar"
                      style={{ height: percent(minutes, longest || 1) }}
                    />
                  )}
                </span>
                <span className="run-outcome">{OUTCOMES[run.conclusion]}</span>
                <span className="run-date">{shortDate(run.started_at) ?? DASH}</span>
              </li>
            );
          })}
        </ol>
      </div>
      <p className="chart-key">
        {count(runs.length)} {runs.length === 1 ? "run" : "runs"}, newest first. Bar height:
        duration.
      </p>
    </div>
  );
}
