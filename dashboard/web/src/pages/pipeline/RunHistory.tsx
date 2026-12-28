import { RunBars, runValues } from "../../charts/RunBars";
import { ShowValues } from "../../components/ShowValues";
import { PipelineSection } from "./PipelineSection";
import { runsTitle } from "./sentences";

export function RunHistory() {
  return (
    <PipelineSection
      label="Run history"
      question="How did recent runs go?"
      title={(run) => runsTitle(run.run_history)}
      actions={(run) =>
        run.run_history?.length ? <ShowValues {...runValues(run.run_history)} /> : null
      }
    >
      {(run) => <RunBars runs={run.run_history} />}
    </PipelineSection>
  );
}
