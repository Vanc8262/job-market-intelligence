import { Section } from "../../components/Section";
import { useSnapshot } from "../../snapshotContext";
import { issuesTitle } from "./sentences";

export function Issues() {
  const { issues } = useSnapshot();
  return (
    <Section label="Export issues" title={issuesTitle(issues)}>
      {issues.length > 0 ? (
        <ul className="notes">
          {issues.map((issue, index) => (
            <li key={index}>{issue}</li>
          ))}
        </ul>
      ) : (
        <p>Every part of the snapshot was built without a recorded problem.</p>
      )}
    </Section>
  );
}
