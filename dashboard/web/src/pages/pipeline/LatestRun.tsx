import type { ReactNode } from "react";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { StatusLight } from "../../components/StatusLight";
import { count, DASH, dateTime, duration } from "../../format";
import type { BuildInfo, Pipeline } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { headerStatus } from "../../status";
import { useNow } from "../../useNow";
import "../facts.css";

/** The snapshot's own build, not the collection run; only a web address becomes a link. */
function buildRows(built: BuildInfo | null): [string, ReactNode][] {
  if (!built) return [["Snapshot build run", "Not recorded"]];
  const run = built.run_url.startsWith("https://") ? (
    <a href={built.run_url}>{built.run_id}</a>
  ) : (
    built.run_id
  );
  return [
    ["Snapshot build run", run],
    ["JMIP commit", built.jmip_commit ?? DASH],
    ["Data commit", built.data_commit ?? DASH],
  ];
}

function runRows(run: Pipeline): [string, ReactNode][] {
  // Without a collection summary the export holds 0 boards and no times.
  const collected = run.run_finished_at !== null || run.targets_attempted > 0;
  return [
    ["Collection started", dateTime(run.run_started_at)],
    ["Collection finished", dateTime(run.run_finished_at)],
    ["Duration", duration(run.run_started_at, run.run_finished_at)],
    [
      "Boards",
      collected
        ? `${count(run.targets_succeeded)} of ${count(run.targets_attempted)} collected, ` +
          `${count(run.targets_failed)} failed`
        : DASH,
    ],
    ["Next scheduled collection, when built", dateTime(run.next_run_at)],
  ];
}

/** The status in words with every reason, then when the run happened and what built this. */
export function LatestRun({ now }: { now?: Date }) {
  const clock = useNow();
  const snapshot = useSnapshot();
  const status = headerStatus(snapshot, now ?? clock);
  const run = snapshot.pipeline;
  return (
    <Section
      label="Latest run"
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
        <table className="run-facts">
          <caption className="visually-hidden">The latest run</caption>
          <tbody>
            {[...runRows(run), ...buildRows(snapshot.built_by)].map(([name, value]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td className="num">{value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <NotAvailable section="pipeline" />
      )}
    </Section>
  );
}
