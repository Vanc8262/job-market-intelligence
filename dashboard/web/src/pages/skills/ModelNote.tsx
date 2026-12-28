import { wholePercent } from "../../format";
import { useSnapshot } from "../../snapshotContext";

/** Which model made the intervals. */
export function ModelNote() {
  const { skills } = useSnapshot();
  if (!skills) return null;
  return (
    <p className="model-note">
      <strong>Advisory.</strong> Intervals and family estimates come from the skill share model,
      stage {skills.model_stage}, version {skills.model_version}, at a{" "}
      {wholePercent(skills.credible_level)} credible level. It changes no rule or threshold by
      itself.
    </p>
  );
}
