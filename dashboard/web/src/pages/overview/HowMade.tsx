import { Link } from "react-router";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { StatusLight } from "../../components/StatusLight";
import { count, DASH, dateTime } from "../../format";
import type { Pipeline } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { headerStatus } from "../../status";
import "../facts.css";

const NBSP = "\u00a0";
const STATES = ["ok", "stale", "suspicious", "dead_candidate", "dead"];

/** The figures of the run; anything the export does not have is a dash, never a zero. */
export function runRows(run: Pipeline): [string, string][] {
  // Without a collection summary the export holds 0 boards and no finish time.
  const collected = run.run_finished_at !== null || run.targets_attempted > 0;
  const passed = run.quality.filter((metric) => metric.passed).length;
  const health = STATES.flatMap((state) => {
    const boards = run.board_counts[state];
    if (boards === undefined || (boards === 0 && state !== "ok")) return [];
    // No-break spaces keep a state and its number on one line.
    return [`${count(boards)} ${state.replace("_", " ")}`.replaceAll(" ", NBSP)];
  });
  const { discovered, removed } = run.lifecycle_events;
  return [
    [
      "Boards collected",
      collected ? `${count(run.targets_succeeded)} of ${count(run.targets_attempted)}` : DASH,
    ],
    [
      "Quality checks",
      run.quality.length > 0 ? `${count(passed)} of ${count(run.quality.length)} passed` : DASH,
    ],
    ["New · removed postings", `${count(discovered)} new · ${count(removed)} removed`],
    ["Board health", health.length > 0 ? health.join(`${NBSP}· `) : DASH],
    ["Next run", dateTime(run.next_run_at)],
  ];
}

/** The status in words with every reason (the header shows only the words), then the run. */
export function HowMade({ now = new Date() }: { now?: Date }) {
  const snapshot = useSnapshot();
  const status = headerStatus(snapshot, now);
  const run = snapshot.pipeline;
  return (
    <Section
      label="How this was made"
      title={<StatusLight light={status.light} text={status.text} />}
      actions={<Limits place="pipeline.status" about="pipeline status" />}
    >
      {status.reasons.length > 0 && (
        <ul className="notes reasons" aria-label="Status reasons">
          {status.reasons.map((reason, index) => (
            <li key={index}>{reason}</li>
          ))}
        </ul>
      )}
      {run ? (
        <>
          <table className="run-facts">
            <caption className="visually-hidden">The latest run</caption>
            <tbody>
              {runRows(run).map(([name, value]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td className="num">{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">
            Run figures include watchlist boards. Market figures never do (
            {count(run.excluded_watchlist)} watchlist postings left out).
          </p>
        </>
      ) : (
        <NotAvailable section="pipeline" />
      )}
      <Link to="/pipeline">Pipeline details →</Link>
    </Section>
  );
}
