import { StatusLight } from "../../components/StatusLight";
import { dateTime } from "../../format";
import { PipelineSection } from "./PipelineSection";
import { STAGE_WORDS, stagesTitle } from "./sentences";

export function Stages() {
  return (
    <PipelineSection
      label="Stages"
      question="Did every stage pass?"
      title={(run) => stagesTitle(run.stages)}
    >
      {(run) => (
        <>
          <ul className="stages" aria-label="Stages of the latest run">
            {run.stages.map((stage) => (
              <li key={stage.name}>
                <strong>{stage.name}</strong>
                <StatusLight {...STAGE_WORDS[stage.status]} />
                <span>{stage.detail}</span>
                <span className="note num">{dateTime(stage.finished_at)}</span>
              </li>
            ))}
          </ul>
          <p className="note">
            Collection fails only when no board was collected. A single failed board shows in the
            status reasons instead.
          </p>
        </>
      )}
    </PipelineSection>
  );
}
