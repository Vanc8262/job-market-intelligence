import { count } from "../../format";
import type { Pipeline } from "../../snapshot";
import { PipelineSection } from "./PipelineSection";
import { EVENTS, fromEarlierRun, lifecycleTitle } from "./sentences";

/** The known event types in their order, then any the export adds. */
function rows(run: Pipeline) {
  const events = run.lifecycle_events;
  const names = [
    ...Object.keys(EVENTS).filter((name) => name in events),
    ...Object.keys(events).filter((name) => !(name in EVENTS)),
  ];
  return names.map((name) => ({
    name,
    text: EVENTS[name]?.text ?? name,
    meaning: EVENTS[name]?.meaning ?? "",
    postings: events[name],
  }));
}

export function Lifecycle() {
  return (
    <PipelineSection
      label="Posting lifecycle"
      question="What changed since the last run?"
      title={(run) =>
        fromEarlierRun(run.stages, "Lifecycle")
          ? "The lifecycle counts are from an earlier run"
          : lifecycleTitle(run.lifecycle_events)
      }
    >
      {(run) => (
        <>
          {fromEarlierRun(run.stages, "Lifecycle") && (
            <p>These counts do not describe the latest collection.</p>
          )}
          {Object.keys(run.lifecycle_events).length > 0 && (
            <table className="plain">
              <caption className="visually-hidden">Lifecycle events</caption>
              <thead>
                <tr>
                  <th scope="col">Event</th>
                  <th scope="col">Postings</th>
                  <th scope="col">What it means</th>
                </tr>
              </thead>
              <tbody>
                {rows(run).map((row) => (
                  <tr key={row.name}>
                    <th scope="row">{row.text}</th>
                    <td className="num">{count(row.postings)}</td>
                    <td>{row.meaning}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="note">
            These counts include watchlist boards. Left out of market figures:{" "}
            {count(run.excluded_watchlist)} watchlist, {count(run.excluded_inactive)} inactive and{" "}
            {count(run.excluded_dead_board)} dead-board postings.
          </p>
        </>
      )}
    </PipelineSection>
  );
}
