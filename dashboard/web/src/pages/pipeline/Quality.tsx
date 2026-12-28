import type { Pipeline } from "../../snapshot";
import { PipelineSection } from "./PipelineSection";
import {
  basisNote,
  fromEarlierRun,
  metricCounts,
  metricName,
  metricThreshold,
  metricValue,
  ruleResult,
  verdictText,
} from "./sentences";

// The result comes second, so a failure shows on a narrow screen without scrolling.
const COLUMNS = [
  "Check",
  "Threshold result",
  "Value",
  "Counts",
  "Threshold",
  "Bayesian verdict",
  "Blocks the gate",
];

function title(run: Pipeline): string {
  if (fromEarlierRun(run.stages, "Quality gate")) {
    return "The quality checks are from an earlier run";
  }
  return `The quality gate ${run.quality_passed ? "passed" : "failed"}`;
}

export function Quality() {
  return (
    <PipelineSection label="Quality checks" question="Is the data sound?" title={title}>
      {(run) => (
        <>
          {fromEarlierRun(run.stages, "Quality gate") && (
            <p>These results do not describe the latest collection.</p>
          )}
          <p className="note">
            {basisNote(run.decision_basis)} The snapshot holds no credible intervals for these
            checks.
          </p>
          {run.quality.length === 0 ? (
            <p>No quality check is listed.</p>
          ) : (
            <div className="table-scroll" role="region" aria-label="Quality checks" tabIndex={0}>
              <table className="values quality">
                <caption className="visually-hidden">Quality checks of the latest build</caption>
                <thead>
                  <tr>
                    {COLUMNS.map((column) => (
                      <th key={column} scope="col">
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {run.quality.map((metric) => (
                    <tr key={metric.name}>
                      <th scope="row">{metricName(metric.name)}</th>
                      <td className={ruleResult(metric) === "Failed" ? "failed" : undefined}>
                        {ruleResult(metric)}
                      </td>
                      <td>{metricValue(metric)}</td>
                      <td>{metricCounts(metric)}</td>
                      <td>{metricThreshold(metric)}</td>
                      <td>{verdictText(metric)}</td>
                      <td>{metric.blocking ? "Yes" : "No"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </PipelineSection>
  );
}
